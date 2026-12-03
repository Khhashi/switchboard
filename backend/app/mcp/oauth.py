"""Sign in to MCP servers with OAuth 2.1, as the MCP authorization spec describes.

Many MCP servers don't hand out API keys. Instead an admin clicks "Connect", signs in at the
service and approves access. The steps:

1. **Discover.** Call the MCP server without a token. It answers 401 and points (in the
   `WWW-Authenticate` header, or at a well-known URL) to its *protected resource metadata*
   (RFC 9728), which names the *authorization server*. That server's metadata (RFC 8414 or
   OpenID discovery) gives the sign-in and token endpoints.
2. **Register.** Switchboard registers itself as a client (dynamic client registration,
   RFC 7591), unless the admin entered a client ID from the service's developer settings.
3. **Sign in.** The admin's browser goes to the authorization endpoint with a PKCE challenge
   (S256), a one-time `state` and the `resource` the token is for (RFC 8707).
4. **Exchange.** The service redirects back with a code, which Switchboard swaps for an
   access token and a refresh token. Both are stored encrypted.
5. **Refresh.** Before each call, an access token that is about to expire is renewed.

Every URL learned along the way gets the same SSRF checks as the server URL itself.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from app.config import Settings
from app.core.ssrf import UnsafeURL, pinned_target
from app.mcp.client import CLIENT_INFO, PROTOCOL_VERSION, _dev_local, validate_server_url

MAX_BYTES = 1_000_000


class OAuthError(Exception):
    """Sign-in could not be set up or completed. The message is safe to show to an admin."""


def redirect_uri(settings: Settings) -> str:
    return f"{settings.app_url.rstrip('/')}/api/mcp-oauth/callback"


# ---------------------------------------------------------------------------- HTTP
def _request(settings: Settings, method: str, url: str, transport: httpx.BaseTransport | None, **kw: Any) -> httpx.Response:
    try:
        url = validate_server_url(url, settings)
    except UnsafeURL as exc:
        raise OAuthError(f"Refused {url[:200]}: {exc}") from exc
    target = url
    extensions: dict[str, Any] = {}
    headers = {"User-Agent": "Switchboard/0.1", "Accept": "application/json", **kw.pop("headers", {})}
    if transport is None and not _dev_local(settings):
        try:
            target, extra, extensions = pinned_target(url)
        except UnsafeURL as exc:
            raise OAuthError(f"Refused {url[:200]}: {exc}") from exc
        headers.update(extra)
    try:
        with (
            httpx.Client(timeout=settings.http_timeout_seconds, follow_redirects=False, transport=transport) as c,
            c.stream(method, target, headers=headers, extensions=extensions, **kw) as resp,
        ):
            body = bytearray()
            for chunk in resp.iter_bytes():  # stop early instead of reading a huge answer into memory
                body += chunk
                if len(body) > MAX_BYTES:
                    raise OAuthError("An answer during sign-in was too large")
            return httpx.Response(resp.status_code, headers=resp.headers, content=bytes(body))
    except httpx.HTTPError as exc:
        raise OAuthError(f"Could not reach {urlsplit(url).hostname} ({type(exc).__name__})") from exc


def _get_json(settings: Settings, url: str, transport: httpx.BaseTransport | None) -> dict[str, Any] | None:
    resp = _request(settings, "GET", url, transport)
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _well_known(url: str, name: str) -> list[str]:
    """RFC 8414 / 9728 well-known URLs: path-inserted first, then the root."""
    p = urlsplit(url)
    origin, path = f"{p.scheme}://{p.netloc}", p.path.rstrip("/")
    return [f"{origin}/.well-known/{name}{path}", f"{origin}/.well-known/{name}"] if path else [f"{origin}/.well-known/{name}"]


def _same(a: str, b: str) -> bool:
    return a.rstrip("/") == b.rstrip("/")


# ---------------------------------------------------------------------------- 1. discover
def discover(settings: Settings, server_url: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Find the authorization server for an MCP server. Returns the OAuth config to store."""
    probe = _request(
        settings,
        "POST",
        server_url,
        transport,
        headers={
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        },
        content=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
            }
        ),
    )
    if probe.status_code != 401:
        raise OAuthError("This server doesn't ask for sign-in. Add it with a key, or without one.")

    candidates: list[str] = []
    if m := re.search(r'resource_metadata="([^"]+)"', probe.headers.get("www-authenticate", "")):
        candidates.append(m.group(1))
    candidates += _well_known(server_url, "oauth-protected-resource")
    prm = next((d for u in candidates if (d := _get_json(settings, u, transport))), None)
    if not prm or not isinstance(prm.get("authorization_servers"), list) or not prm["authorization_servers"]:
        raise OAuthError("The server didn't say where to sign in (no protected resource metadata)")

    resource = str(prm.get("resource") or server_url)
    if urlsplit(resource).netloc.lower() != urlsplit(server_url).netloc.lower():
        raise OAuthError("The server's metadata names a different resource")  # RFC 9728 §3.3

    issuer = str(prm["authorization_servers"][0])
    meta = None
    for u in (
        _well_known(issuer, "oauth-authorization-server")
        + _well_known(issuer, "openid-configuration")
        + [f"{issuer.rstrip('/')}/.well-known/openid-configuration"]
    ):
        if (d := _get_json(settings, u, transport)) and d.get("authorization_endpoint") and d.get("token_endpoint"):
            meta = d
            break
    if not meta:
        raise OAuthError("Could not read the sign-in server's metadata")
    if not _same(str(meta.get("issuer", "")), issuer):
        raise OAuthError("The sign-in server's metadata is for a different issuer")  # RFC 8414 §3.3
    if "S256" not in (meta.get("code_challenge_methods_supported") or []):
        raise OAuthError("The sign-in server doesn't support PKCE (S256), which is required")
    for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
        if meta.get(key):
            try:
                validate_server_url(str(meta[key]), settings)
            except UnsafeURL as exc:
                raise OAuthError(f"The sign-in server's {key.replace('_', ' ')} was refused: {exc}") from exc

    scopes = prm.get("scopes_supported")
    return {
        "issuer": issuer,
        "authorization_endpoint": str(meta["authorization_endpoint"]),
        "token_endpoint": str(meta["token_endpoint"]),
        "registration_endpoint": str(meta.get("registration_endpoint") or ""),
        "auth_methods": [str(x) for x in meta.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]],
        "resource": resource,
        "scope": " ".join(str(s) for s in scopes)[:1000] if isinstance(scopes, list) else "",
    }


# ---------------------------------------------------------------------------- 2. register
def register(
    settings: Settings, oauth: dict[str, Any], transport: httpx.BaseTransport | None = None, client_id: str = "", client_secret: str = ""
) -> dict[str, Any]:
    """Add client credentials to the OAuth config: the admin's, or from dynamic registration."""
    if client_id:
        method = "client_secret_basic" if client_secret and "client_secret_basic" in oauth["auth_methods"] else "client_secret_post"
        return {**oauth, "client_id": client_id, "client_secret": client_secret, "client_auth": method if client_secret else "none"}
    if not oauth["registration_endpoint"]:
        raise OAuthError("This service needs a client ID. Create one in its developer settings and enter it here.")
    resp = _request(
        settings,
        "POST",
        oauth["registration_endpoint"],
        transport,
        json={
            "client_name": "Switchboard",
            "redirect_uris": [redirect_uri(settings)],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
    )
    if resp.status_code not in (200, 201):
        raise OAuthError(f"The service refused to register Switchboard (HTTP {resp.status_code})")
    try:
        reg = resp.json()
    except ValueError as exc:
        raise OAuthError("The service's registration answer was not JSON") from exc
    if not isinstance(reg, dict) or not reg.get("client_id"):
        raise OAuthError("The service's registration answer had no client ID")
    secret = str(reg.get("client_secret") or "")
    method = str(reg.get("token_endpoint_auth_method") or ("client_secret_basic" if secret else "none"))
    return {**oauth, "client_id": str(reg["client_id"]), "client_secret": secret, "client_auth": method}


# ---------------------------------------------------------------------------- 3. sign in
def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(settings: Settings, oauth: dict[str, Any], state: str, challenge: str) -> str:
    params = {
        "response_type": "code",
        "client_id": oauth["client_id"],
        "redirect_uri": redirect_uri(settings),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "resource": oauth["resource"],
    }
    if oauth.get("scope"):
        params["scope"] = oauth["scope"]
    sep = "&" if "?" in oauth["authorization_endpoint"] else "?"
    return f"{oauth['authorization_endpoint']}{sep}{urlencode(params)}"


# ---------------------------------------------------------------------------- 4 + 5. tokens
def _token_request(
    settings: Settings, oauth: dict[str, Any], form: dict[str, str], transport: httpx.BaseTransport | None
) -> dict[str, Any]:
    form = {**form, "client_id": oauth["client_id"], "resource": oauth["resource"]}
    headers: dict[str, str] = {}
    if oauth.get("client_secret"):
        if oauth.get("client_auth") == "client_secret_basic":
            raw = f"{oauth['client_id']}:{oauth['client_secret']}".encode()
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
        else:
            form["client_secret"] = oauth["client_secret"]
    resp = _request(settings, "POST", oauth["token_endpoint"], transport, data=form, headers=headers)
    try:
        body = resp.json()
    except ValueError:
        body = {}
    if resp.status_code != 200 or not isinstance(body, dict) or not body.get("access_token"):
        reason = str(body.get("error", "")) if isinstance(body, dict) else ""
        raise OAuthError(f"The sign-in server refused the token request{f' ({reason[:60]})' if reason else ''}")
    if str(body.get("token_type", "bearer")).lower() != "bearer":
        raise OAuthError("The sign-in server issued a token type Switchboard can't use")
    try:
        lifetime = max(60, min(int(body.get("expires_in") or 3600), 60 * 60 * 24 * 30))
    except (TypeError, ValueError):
        lifetime = 3600
    return {
        **oauth,
        "access_token": str(body["access_token"]),
        "refresh_token": str(body.get("refresh_token") or oauth.get("refresh_token") or ""),  # some servers rotate it
        "expires_at": time.time() + lifetime,
    }


def exchange_code(
    settings: Settings, oauth: dict[str, Any], code: str, verifier: str, transport: httpx.BaseTransport | None = None
) -> dict[str, Any]:
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(settings), "code_verifier": verifier}
    return _token_request(settings, oauth, form, transport)


def refresh(settings: Settings, oauth: dict[str, Any], transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    if not oauth.get("refresh_token"):
        raise OAuthError("The sign-in has expired. Connect the server again.")
    return _token_request(settings, oauth, {"grant_type": "refresh_token", "refresh_token": oauth["refresh_token"]}, transport)


def needs_refresh(oauth: dict[str, Any]) -> bool:
    return float(oauth.get("expires_at") or 0) - 60 < time.time()


def bearer(oauth: dict[str, Any]) -> str:
    return f"Bearer {oauth['access_token']}"


# ---------------------------------------------------------------------------- stored servers
def server_authorization(db: Any, settings: Settings, server: Any, transport: httpx.BaseTransport | None = None) -> str:
    """The Authorization header for a stored McpServer, refreshing an OAuth token if needed."""
    if server.auth_mode != "oauth":
        return str(server.auth_header or "")
    oauth = dict(server.oauth or {})
    if not oauth.get("access_token") or server.status == "needs_auth":
        raise OAuthError("This server isn't connected. An admin needs to click Connect.")
    if needs_refresh(oauth):
        # Many services give a new refresh token each time and reject the old one. If two runs
        # refreshed at once, the second would fail, so only one refreshes; the other then reads
        # the new token from the database. (One lock per process: see Limitations in the docs.)
        with _refresh_lock(server.id):
            db.refresh(server)
            oauth = dict(server.oauth or {})
            if needs_refresh(oauth):
                try:
                    oauth = refresh(settings, oauth, transport)
                except OAuthError:
                    server.status = "needs_auth"
                    db.commit()
                    raise
                server.oauth = oauth
                db.commit()
    return bearer(oauth)


_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _refresh_lock(server_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(server_id, threading.Lock())
