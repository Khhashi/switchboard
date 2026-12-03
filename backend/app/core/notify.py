"""Notifications when an agent run is waiting for approval.

The message says WHICH agent and WHICH actions are waiting, never the action's arguments or
anything the agent read: the chat service receiving it is outside Switchboard, and the
details (customer names, amounts) stay behind the login. The person clicks through to decide.

Delivery is best effort. A failing webhook is logged and never fails or delays the run for
longer than the timeout.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import Settings
from app.core.ssrf import UnsafeURL, resolve_public, validate_webhook_url

log = logging.getLogger(__name__)

FORMATS = ("slack", "discord", "ntfy", "json")


class NotifyError(Exception):
    pass


def approval_message(agent_name: str, tools: list[str], link: str) -> str:
    actions = ", ".join(sorted(set(tools))) or "an action"
    return f"Switchboard: “{agent_name}” is waiting for your approval ({actions}). Review it here: {link}"


def build_request(fmt: str, *, title: str, text: str, link: str, data: dict[str, Any]) -> tuple[dict[str, str], bytes | None, Any]:
    """Return (headers, raw body, json body) for one notification in the given format."""
    if fmt == "slack":
        return {}, None, {"text": text}
    if fmt == "discord":
        return {}, None, {"content": text[:2000], "allowed_mentions": {"parse": []}}
    if fmt == "ntfy":
        # ntfy reads these headers; header values must be plain ASCII.
        ascii_title = title.encode("ascii", "replace").decode()
        return {"Title": ascii_title, "Click": link, "Tags": "hourglass"}, text.encode(), None
    if fmt == "json":
        return {}, None, data
    raise NotifyError(f"Unknown format {fmt!r}")


def send(
    settings: Settings,
    url: str,
    fmt: str,
    *,
    title: str,
    text: str,
    link: str,
    data: dict[str, Any],
    transport: httpx.BaseTransport | None = None,
) -> None:
    """Send one notification. Raises NotifyError with a short reason if it was not delivered."""
    try:
        url = validate_webhook_url(url)
    except UnsafeURL as exc:
        raise NotifyError(str(exc)) from exc
    headers, raw, body = build_request(fmt, title=title, text=text, link=link, data=data)
    headers["User-Agent"] = "Switchboard-Notify/0.1"
    extensions: dict[str, Any] = {}
    target = url
    if transport is None:  # real network: connect only to a validated public IP
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port or 443
        try:
            ip = resolve_public(host, port)
        except UnsafeURL as exc:
            raise NotifyError(str(exc)) from exc
        netloc = f"[{ip}]" if ":" in ip else ip
        target = f"https://{netloc}:{port}{parts.path}" + (f"?{parts.query}" if parts.query else "")
        extensions = {"sni_hostname": host}
        headers["Host"] = host if port == 443 else f"{host}:{port}"
    try:
        with httpx.Client(timeout=settings.notify_timeout_seconds, follow_redirects=False, transport=transport) as c:
            resp = c.post(target, headers=headers, content=raw, json=body, extensions=extensions)
    except httpx.HTTPError as exc:
        raise NotifyError(f"Could not reach the webhook ({type(exc).__name__})") from exc
    if resp.status_code >= 300:
        raise NotifyError(f"The webhook answered HTTP {resp.status_code}")


def run_link(settings: Settings, run_id: str) -> str:
    return f"{settings.app_url.rstrip('/')}/app/runs/{run_id}"


def notify_approval(
    settings: Settings,
    *,
    url: str | None,
    fmt: str,
    org_name: str,
    agent_name: str,
    run_id: str,
    tools: list[str],
    transport: httpx.BaseTransport | None = None,
) -> bool:
    """Tell the organisation that a run is waiting. Returns True if delivered."""
    if not url:
        return False
    link = run_link(settings, run_id)
    data = {
        "event": "approval.requested",
        "organisation": org_name,
        "agent": agent_name,
        "run_id": run_id,
        "actions": sorted(set(tools)),
        "url": link,
    }
    try:
        send(
            settings,
            url,
            fmt,
            title="Approval needed",
            text=approval_message(agent_name, tools, link),
            link=link,
            data=data,
            transport=transport,
        )
    except NotifyError as exc:
        log.warning("Approval notification for run %s not delivered: %s", run_id, exc)
        return False
    return True
