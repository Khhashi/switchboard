"""A small client for remote MCP servers (Model Context Protocol, "Streamable HTTP" transport).

MCP is an open standard for giving AI agents tools. A server describes its tools (name,
description, JSON Schema for the arguments) and runs them when asked. This client speaks just
the part Switchboard needs, over JSON-RPC 2.0:

    initialize  →  notifications/initialized  →  tools/list  or  tools/call

Every POST may be answered with plain JSON or with a short Server-Sent Events stream, and the
server may hand out an `Mcp-Session-Id` that must be sent back. Each operation opens its own
short session, so there is no long-lived state to leak between organisations or runs.

Only remote servers over https are supported. Local "stdio" servers would mean running
arbitrary programs on the Switchboard host, which is not something a web app should allow.
"""

from __future__ import annotations

import contextlib
import itertools
import json
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import Settings
from app.core.ssrf import UnsafeURL, pinned_target, validate_webhook_url

PROTOCOL_VERSION = "2025-06-18"
MAX_RESPONSE_BYTES = 2_000_000
CLIENT_INFO = {"name": "switchboard", "version": "0.1"}


class MCPError(Exception):
    """The server could not be reached, refused, or answered with an error."""


def _dev_local(settings: Settings) -> bool:
    return settings.mcp_allow_private_hosts and settings.environment != "production"


def validate_server_url(url: str, settings: Settings) -> str:
    if _dev_local(settings):
        # Development only: lets you try a server running on your own machine.
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.fragment:
            raise UnsafeURL("Use an http(s) URL without credentials or a fragment")
        return url.strip()
    return validate_webhook_url(url)


class MCPClient:
    def __init__(self, settings: Settings, url: str, authorization: str = "", transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.url = validate_server_url(url, settings)
        self.authorization = authorization
        self.transport = transport
        self.session_id: str | None = None
        self.server_name = ""
        self.protocol = PROTOCOL_VERSION
        self._ids = itertools.count(1)
        self._client: httpx.Client | None = None
        self._target = self.url
        self._extra_headers: dict[str, str] = {}
        self._extensions: dict[str, Any] = {}

    # ------------------------------------------------------------------ lifecycle
    def __enter__(self) -> MCPClient:
        if self.transport is None and not _dev_local(self.settings):
            try:  # connect only to the public IP we checked (defeats DNS rebinding)
                self._target, self._extra_headers, self._extensions = pinned_target(self.url)
            except UnsafeURL as exc:
                raise MCPError(str(exc)) from exc
        self._client = httpx.Client(timeout=self.settings.http_timeout_seconds, follow_redirects=False, transport=self.transport)
        try:
            result = self._request(
                "initialize",
                {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
            )
            self.protocol = str(result.get("protocolVersion") or PROTOCOL_VERSION)[:20]
            raw_info = result.get("serverInfo")
            info: dict[str, Any] = raw_info if isinstance(raw_info, dict) else {}
            self.server_name = str(info.get("title") or info.get("name") or "")[:200]
            self._notify("notifications/initialized")
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        if self._client is None:
            return
        if self.session_id:  # politely end the session; errors here don't matter
            with contextlib.suppress(httpx.HTTPError):
                self._client.delete(self._target, headers=self._headers(), extensions=self._extensions)
        self._client.close()
        self._client = None

    # ------------------------------------------------------------------ operations
    def list_tools(self, limit: int = 100) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(10):  # at most 10 pages
            result = self._request("tools/list", {"cursor": cursor} if cursor else {})
            page = result.get("tools")
            if not isinstance(page, list):
                raise MCPError("The server returned no tool list")
            tools.extend(t for t in page if isinstance(t, dict))
            cursor = result.get("nextCursor")
            if not cursor or len(tools) >= limit:
                break
        return tools[:limit]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._request("tools/call", {"name": name, "arguments": arguments})

    # ------------------------------------------------------------------ JSON-RPC over HTTP
    def _headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": "Switchboard-MCP/0.1",
            "MCP-Protocol-Version": self.protocol,
            **self._extra_headers,
        }
        if self.authorization:
            h["Authorization"] = self.authorization
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        assert self._client is not None
        try:
            with self._client.stream("POST", self._target, headers=self._headers(), json=body, extensions=self._extensions) as resp:
                chunks, size = [], 0
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise MCPError("The server's answer was too large")
                    chunks.append(chunk)
                return httpx.Response(resp.status_code, headers=resp.headers, content=b"".join(chunks))
        except httpx.HTTPError as exc:
            raise MCPError(f"Could not reach the MCP server ({type(exc).__name__})") from exc

    def _notify(self, method: str) -> None:
        resp = self._post({"jsonrpc": "2.0", "method": method})
        if resp.status_code >= 400:
            raise MCPError(f"The MCP server answered HTTP {resp.status_code}")

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        req_id = next(self._ids)
        resp = self._post({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        if resp.status_code in (401, 403):
            raise MCPError("The MCP server rejected the credentials")
        if 300 <= resp.status_code < 400:
            raise MCPError("The MCP server answered with a redirect, which is not followed")
        if resp.status_code >= 400:
            raise MCPError(f"The MCP server answered HTTP {resp.status_code}")
        if sid := resp.headers.get("mcp-session-id"):
            self.session_id = sid[:200]
        message = _find_response(resp, req_id)
        if "error" in message:
            err = message["error"] if isinstance(message["error"], dict) else {}
            raise MCPError(f"MCP error: {str(err.get('message', 'unknown'))[:300]}")
        result = message.get("result")
        if not isinstance(result, dict):
            raise MCPError("The MCP server sent an invalid answer")
        return result


def _find_response(resp: httpx.Response, req_id: int) -> dict[str, Any]:
    ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    candidates: list[Any] = []
    try:
        if ctype == "text/event-stream":
            for event in resp.text.split("\n\n"):
                data = "\n".join(line[5:].lstrip() for line in event.splitlines() if line.startswith("data:"))
                if data:
                    candidates.append(json.loads(data))
        else:
            candidates.append(resp.json())
    except ValueError as exc:
        raise MCPError("The MCP server sent something that is not JSON") from exc
    flat: list[Any] = []
    for c in candidates:
        flat.extend(c if isinstance(c, list) else [c])
    for msg in flat:
        if isinstance(msg, dict) and msg.get("id") == req_id and ("result" in msg or "error" in msg):
            return msg
    raise MCPError("The MCP server did not answer the request")


def result_to_output(result: dict[str, Any]) -> tuple[bool, Any]:
    """Turn a tools/call result into (is_error, value for the model)."""
    parts: list[str] = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text", "")))
        elif kind == "resource" and isinstance(item.get("resource"), dict) and "text" in item["resource"]:
            parts.append(str(item["resource"]["text"]))
        elif kind == "resource_link":
            parts.append(f"[link: {str(item.get('uri', ''))[:500]}]")
        else:
            parts.append(f"[{kind or 'unknown'} content omitted]")
    out: dict[str, Any] = {"text": "\n".join(parts)}
    if isinstance(result.get("structuredContent"), dict):
        out["structured"] = result["structuredContent"]
    return bool(result.get("isError")), out
