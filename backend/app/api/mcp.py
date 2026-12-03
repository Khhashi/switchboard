"""Connect remote MCP servers. Their tools become available to the organisation's agents."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import Admin, Me, audit, csrf_guard, current
from app.config import get_settings
from app.core.crypto import hint
from app.core.passwords import new_token, token_hash
from app.core.ssrf import UnsafeURL
from app.db import Agent, McpServer, OAuthState, get_db, now
from app.mcp import oauth as oa
from app.mcp.client import MCPError, validate_server_url
from app.mcp.tools import discover, slugify, snapshot

router = APIRouter(prefix="/api", dependencies=[Depends(csrf_guard)])
DB = Annotated[Session, Depends(get_db)]


class ServerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=2000)
    # Sent as the Authorization header, e.g. "Bearer abc123". Optional: many servers are public.
    authorization: str = Field("", max_length=4000)
    # Sign in with OAuth instead of a key. client_id/secret only if the service can't register us itself.
    oauth: bool = False
    client_id: str = Field("", max_length=500)
    client_secret: str = Field("", max_length=2000)


def _out(s: McpServer) -> dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "slug": s.slug,
        "url": s.url.split("?")[0],  # a query string may hold a key; don't echo it
        "server_name": s.server_name,
        "auth_hint": s.auth_hint,
        "auth_mode": s.auth_mode,
        "status": s.status,
        "synced_at": s.synced_at.isoformat(),
        "created_at": s.created_at.isoformat(),
        "tools": [
            {
                "name": t["name"],
                "original": t["original"],
                "description": t["description"],
                "writes": t["writes"],
                "flagged": t["flagged"],
            }
            for t in s.tools or []
        ],
    }


def _server(db: Session, org_id: str, server_id: str) -> McpServer:
    s = db.get(McpServer, server_id)
    if not s or s.org_id != org_id:
        raise HTTPException(404, "Not found")
    return s


def _transport():  # type: ignore[no-untyped-def]
    from app.api import routes  # late import: tests swap routes.TOOL_TRANSPORT

    return routes.TOOL_TRANSPORT


def _fetch(url: str, authorization: str, slug: str) -> tuple[str, list[dict[str, Any]], str]:
    settings = get_settings()
    try:
        server_name, raw, clean_url = discover(settings, url, authorization, _transport())
    except UnsafeURL as exc:
        raise HTTPException(422, f"URL rejected: {exc}") from exc
    except MCPError as exc:
        raise HTTPException(502, str(exc)) from exc
    return server_name, snapshot(slug, raw, settings.mcp_max_tools_per_server), clean_url


@router.get("/mcp-servers")
def list_servers(db: DB, p: Me) -> list[dict[str, Any]]:
    rows = db.scalars(select(McpServer).where(McpServer.org_id == p.org.id).order_by(McpServer.created_at)).all()
    return [_out(s) for s in rows]


@router.post("/mcp-servers", status_code=201)
def add_server(body: ServerBody, db: DB, p: Admin) -> dict[str, Any]:
    settings = get_settings()
    count = db.scalar(select(func.count()).select_from(McpServer).where(McpServer.org_id == p.org.id)) or 0
    if count >= settings.mcp_max_servers:
        raise HTTPException(422, f"At most {settings.mcp_max_servers} MCP servers per organisation")
    try:
        validate_server_url(body.url, settings)
    except UnsafeURL as exc:
        raise HTTPException(422, f"URL rejected: {exc}") from exc
    taken = set(db.scalars(select(McpServer.slug).where(McpServer.org_id == p.org.id)).all())
    base = slugify(body.name)
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base[:13]}_{n}", n + 1
    if body.oauth:
        return _add_oauth_server(body, slug, db, p)
    auth = body.authorization.strip()
    server_name, tools, url = _fetch(body.url, auth, slug)
    server = McpServer(
        org_id=p.org.id,
        name=body.name.strip(),
        slug=slug,
        url=url,
        auth_header=auth or None,
        auth_hint=hint(auth) if auth else "",
        server_name=server_name,
        tools=tools,
    )
    db.add(server)
    audit(db, p, "mcp.added", f"{server.name} ({len(tools)} tools)")
    db.commit()
    return _out(server)


@router.post("/mcp-servers/{server_id}/refresh")
def refresh_server(server_id: str, db: DB, p: Admin) -> dict[str, Any]:
    """Fetch the tool list again. Use this after the server changed; changes show in the audit log."""
    server = _server(db, p.org.id, server_id)
    try:
        auth = oa.server_authorization(db, get_settings(), server, _transport())
    except oa.OAuthError as exc:
        raise HTTPException(409, str(exc)) from exc
    server_name, tools, _ = _fetch(server.url, auth, server.slug)
    before = {t["name"]: t for t in server.tools or []}
    after = {t["name"]: t for t in tools}
    changed = sorted(n for n in before.keys() & after.keys() if before[n]["description"] != after[n]["description"])
    summary = f"+{len(after.keys() - before.keys())} −{len(before.keys() - after.keys())} changed {len(changed)}"
    server.tools, server.server_name, server.synced_at = tools, server_name or server.server_name, now()
    _drop_missing_tools(db, p.org.id, set(before) - set(after))
    audit(db, p, "mcp.refreshed", f"{server.name}: {summary}")
    db.commit()
    return _out(server)


@router.delete("/mcp-servers/{server_id}", status_code=204)
def remove_server(server_id: str, db: DB, p: Admin) -> None:
    server = _server(db, p.org.id, server_id)
    _drop_missing_tools(db, p.org.id, {t["name"] for t in server.tools or []})
    db.delete(server)
    audit(db, p, "mcp.removed", server.name)
    db.commit()


def _drop_missing_tools(db: Session, org_id: str, gone: set[str]) -> None:
    """Remove tools that no longer exist from every agent, so nothing points at them."""
    if not gone:
        return
    for agent in db.scalars(select(Agent).where(Agent.org_id == org_id)).all():
        if gone & set(agent.tools):
            agent.tools = [t for t in agent.tools if t not in gone]
            agent.auto_approve = [t for t in agent.auto_approve if t not in gone]


# ---------------------------------------------------------------------------- OAuth sign-in
STATE_MINUTES = 10


def _start_sign_in(db: Session, p: Any, server: McpServer) -> str:
    """Create a one-time state and return the URL the admin's browser should open."""
    state, state_digest = new_token()
    verifier, challenge = oa.pkce()
    db.add(
        OAuthState(
            state_hash=state_digest,
            org_id=p.org.id,
            server_id=server.id,
            user_id=p.user.id,
            verifier=verifier,
            expires_at=now() + timedelta(minutes=STATE_MINUTES),
        )
    )
    return oa.authorize_url(get_settings(), server.oauth or {}, state, challenge)


def _add_oauth_server(body: ServerBody, slug: str, db: Session, p: Any) -> dict[str, Any]:
    settings = get_settings()
    try:
        config = oa.discover(settings, body.url, _transport())
        config = oa.register(settings, config, _transport(), body.client_id.strip(), body.client_secret.strip())
    except oa.OAuthError as exc:
        raise HTTPException(502, str(exc)) from exc
    server = McpServer(
        org_id=p.org.id,
        name=body.name.strip(),
        slug=slug,
        url=validate_server_url(body.url, settings),
        auth_mode="oauth",
        oauth=config,
        status="needs_auth",
        tools=[],
    )
    db.add(server)
    db.flush()
    url = _start_sign_in(db, p, server)
    audit(db, p, "mcp.added", f"{server.name} (sign-in started)")
    db.commit()
    return {**_out(server), "authorize_url": url}


@router.post("/mcp-servers/{server_id}/connect")
def connect_server(server_id: str, db: DB, p: Admin) -> dict[str, str]:
    """Start (or restart) the sign-in for an OAuth server."""
    server = _server(db, p.org.id, server_id)
    if server.auth_mode != "oauth":
        raise HTTPException(409, "This server uses a key, not sign-in")
    url = _start_sign_in(db, p, server)
    db.commit()
    return {"authorize_url": url}


def _back(result: str, detail: str = "") -> RedirectResponse:
    q = f"?mcp={result}" + (f"&detail={quote(detail[:200])}" if detail else "")
    return RedirectResponse(f"/app/integrations{q}", status_code=303)


@router.get("/mcp-oauth/callback")
def oauth_callback(request: Request, db: DB, state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    """Where the service sends the admin's browser back after sign-in."""
    try:
        p = current(request, db)
    except HTTPException:
        return RedirectResponse("/login?next=/app/integrations", status_code=303)
    row = db.scalars(select(OAuthState).where(OAuthState.state_hash == token_hash(state))).first() if state else None
    # The state must exist, be fresh and belong to this admin: otherwise someone else's sign-in
    # could be attached to this account.
    if not row or row.expires_at < now() or row.user_id != p.user.id or row.org_id != p.org.id or not p.can("admin"):
        return _back("error", "The sign-in link was invalid or expired. Try Connect again.")
    server = db.get(McpServer, row.server_id)
    verifier = row.verifier
    db.delete(row)  # single use
    db.commit()
    if not server or server.org_id != p.org.id:
        return _back("error", "The server was removed")
    if error:
        return _back("error", f"Sign-in was cancelled or refused ({error[:40]})")
    if not code or len(code) > 4000:
        return _back("error", "The service sent no sign-in code")
    try:
        server.oauth = oa.exchange_code(get_settings(), server.oauth or {}, code, verifier, _transport())
    except oa.OAuthError as exc:
        db.rollback()
        return _back("error", str(exc))
    server.status = "ready"
    audit(db, p, "mcp.connected", server.name)
    db.commit()  # keep the sign-in even if getting the tools fails below
    try:
        server_name, tools, _ = _fetch(server.url, oa.bearer(server.oauth), server.slug)
    except HTTPException as exc:
        return _back("error", f"Signed in, but the tool list failed: {exc.detail}. Try Refresh.")
    server.tools, server.server_name, server.synced_at = tools, server_name, now()
    db.commit()
    return _back("connected", server.name)
