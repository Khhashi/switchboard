"""Signing in to MCP servers with OAuth: finding the sign-in server, PKCE, tokens and refresh."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.api import routes
from app.config import Settings
from app.db import McpServer
from app.mcp import oauth as oa

from .test_api import client  # noqa: F401  (fixture)
from .test_mcp import TOOLS

MCP = "https://mcp.example.com/mcp"
AS = "https://auth.example.com"
S = Settings(app_secret_key="k-123456789")  # type: ignore[arg-type]


class FakeOAuth:
    """An MCP server that needs a token, plus its authorization server."""

    def __init__(self) -> None:
        self.as_meta: dict[str, Any] = {
            "issuer": AS,
            "authorization_endpoint": f"{AS}/authorize",
            "token_endpoint": f"{AS}/token",
            "registration_endpoint": f"{AS}/register",
            "code_challenge_methods_supported": ["S256"],
        }
        self.header_hint = True  # point to metadata in WWW-Authenticate
        self.codes: dict[str, dict[str, Any]] = {}
        self.valid_tokens: set[str] = set()
        self.refresh_tokens: set[str] = set()
        self.token_requests: list[dict[str, list[str]]] = []
        self.issued = 0
        self.lifetime = 3600
        self.transport = httpx.MockTransport(self.handle)

    def sign_in(self, authorize_url: str) -> str:
        """What the browser + sign-in page do: return the code the service would redirect with."""
        q = {k: v[0] for k, v in parse_qs(urlsplit(authorize_url).query).items()}
        assert q["response_type"] == "code" and q["code_challenge_method"] == "S256" and q["resource"] == MCP
        code = f"code-{len(self.codes)}"
        self.codes[code] = q
        return code

    def _tokens(self) -> httpx.Response:
        self.issued += 1
        access, refresh = f"at-{self.issued}", f"rt-{self.issued}"
        self.valid_tokens = {access}
        self.refresh_tokens.add(refresh)
        return httpx.Response(
            200, json={"access_token": access, "token_type": "Bearer", "expires_in": self.lifetime, "refresh_token": refresh}
        )

    def handle(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url == f"{AS}/.well-known/oauth-authorization-server":
            return httpx.Response(200, json=self.as_meta)
        if url == "https://mcp.example.com/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json={"resource": MCP, "authorization_servers": [AS], "scopes_supported": ["tools"]})
        if url == f"{AS}/register":
            body = json.loads(req.content)
            assert body["redirect_uris"] == [oa.redirect_uri(S)]
            return httpx.Response(201, json={"client_id": "dyn-client", "token_endpoint_auth_method": "none"})
        if url == f"{AS}/token":
            form = parse_qs(req.content.decode())
            self.token_requests.append(form)
            f = {k: v[0] for k, v in form.items()}
            assert f["resource"] == MCP
            if f["grant_type"] == "authorization_code":
                q = self.codes.pop(f["code"], None)
                challenge = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                if not q or q["code_challenge"] != challenge or q["redirect_uri"] != f["redirect_uri"]:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return self._tokens()
            if f["grant_type"] == "refresh_token" and f["refresh_token"] in self.refresh_tokens:
                self.refresh_tokens.discard(f["refresh_token"])  # rotation
                return self._tokens()
            return httpx.Response(400, json={"error": "invalid_grant"})
        if url.startswith(MCP):
            token = req.headers.get("authorization", "").removeprefix("Bearer ")
            if token not in self.valid_tokens:
                hint = 'Bearer resource_metadata="https://mcp.example.com/.well-known/oauth-protected-resource/mcp"'
                return httpx.Response(401, headers={"www-authenticate": hint} if self.header_hint else {})
            if req.method == "DELETE":
                return httpx.Response(204)
            msg = json.loads(req.content)
            if msg.get("id") is None:
                return httpx.Response(202)
            result: dict[str, Any] = {
                "initialize": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "Notes"}, "capabilities": {}},
                "tools/list": {"tools": TOOLS[:2]},
                "tools/call": {"content": [{"type": "text", "text": "ok"}]},
            }.get(msg["method"], {})
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})
        return httpx.Response(404)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeOAuth:
    f = FakeOAuth()
    monkeypatch.setattr(routes, "TOOL_TRANSPORT", f.transport)
    return f


# --------------------------------------------------------------------------- discovery
def test_discovery_and_checks(fake: FakeOAuth) -> None:
    cfg = oa.discover(S, MCP, fake.transport)
    assert cfg["token_endpoint"] == f"{AS}/token" and cfg["resource"] == MCP and cfg["scope"] == "tools"
    fake.header_hint = False  # falls back to the well-known URL
    assert oa.discover(S, MCP, fake.transport)["issuer"] == AS

    fake.as_meta["issuer"] = "https://evil.example.com"
    with pytest.raises(oa.OAuthError, match="different issuer"):
        oa.discover(S, MCP, fake.transport)
    fake.as_meta["issuer"] = AS
    fake.as_meta["code_challenge_methods_supported"] = ["plain"]
    with pytest.raises(oa.OAuthError, match="PKCE"):
        oa.discover(S, MCP, fake.transport)
    fake.as_meta["code_challenge_methods_supported"] = ["S256"]
    fake.as_meta["token_endpoint"] = "https://10.0.0.1/token"
    with pytest.raises(oa.OAuthError, match="refused"):
        oa.discover(S, MCP, fake.transport)

    open_server = httpx.MockTransport(lambda r: httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {}}))
    with pytest.raises(oa.OAuthError, match="doesn't ask for sign-in"):
        oa.discover(S, MCP, open_server)


def test_too_large_answer_is_refused() -> None:
    sent: list[int] = []

    def huge() -> Any:
        for _ in range(100):
            sent.append(1)
            yield b"x" * 100_000

    transport = httpx.MockTransport(lambda r: httpx.Response(401, headers={"www-authenticate": "Bearer"}, content=huge()))
    with pytest.raises(oa.OAuthError, match="too large"):
        oa.discover(S, MCP, transport)
    assert len(sent) < 20  # stopped early, didn't read all 10 MB


def test_pkce_and_authorize_url() -> None:
    verifier, challenge = oa.pkce()
    assert 43 <= len(verifier) <= 128
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    cfg = {"authorization_endpoint": f"{AS}/authorize?tenant=x", "client_id": "c", "resource": MCP, "scope": ""}
    url = oa.authorize_url(S, cfg, "st", challenge)
    assert url.startswith(f"{AS}/authorize?tenant=x&") and "scope" not in url


# --------------------------------------------------------------------------- tokens
def _signed_in(fake: FakeOAuth) -> dict[str, Any]:
    cfg = oa.register(S, oa.discover(S, MCP, fake.transport), fake.transport)
    verifier, challenge = oa.pkce()
    code = fake.sign_in(oa.authorize_url(S, cfg, "st", challenge))
    return oa.exchange_code(S, cfg, code, verifier, fake.transport)


def test_exchange_and_refresh(fake: FakeOAuth) -> None:
    cfg = _signed_in(fake)
    assert cfg["access_token"] == "at-1" and cfg["refresh_token"] == "rt-1" and not oa.needs_refresh(cfg)
    assert oa.bearer(cfg) == "Bearer at-1"

    cfg = oa.refresh(S, {**cfg, "expires_at": time.time() - 1}, fake.transport)
    assert cfg["access_token"] == "at-2" and cfg["refresh_token"] == "rt-2"  # rotated
    with pytest.raises(oa.OAuthError, match="refused"):
        oa.refresh(S, {**cfg, "refresh_token": "rt-1"}, fake.transport)  # old one no longer works
    with pytest.raises(oa.OAuthError, match="expired"):
        oa.refresh(S, {**cfg, "refresh_token": ""}, fake.transport)


def test_code_needs_the_right_verifier(fake: FakeOAuth) -> None:
    cfg = oa.register(S, oa.discover(S, MCP, fake.transport), fake.transport)
    _, challenge = oa.pkce()
    code = fake.sign_in(oa.authorize_url(S, cfg, "st", challenge))
    other_verifier, _ = oa.pkce()
    with pytest.raises(oa.OAuthError, match="invalid_grant"):
        oa.exchange_code(S, cfg, code, other_verifier, fake.transport)


def test_server_authorization_refreshes_and_saves(fake: FakeOAuth) -> None:
    class Db:
        commits = 0

        def commit(self) -> None:
            self.commits += 1

        def refresh(self, obj: Any) -> None:
            pass

    db = Db()
    server = SimpleNamespace(id="s1", auth_mode="oauth", status="ready", oauth={**_signed_in(fake), "expires_at": time.time() - 1})
    assert oa.server_authorization(db, S, server, fake.transport) == "Bearer at-2"
    assert server.oauth["access_token"] == "at-2" and db.commits == 1

    fake.refresh_tokens.clear()  # revoked
    server.oauth = {**server.oauth, "expires_at": time.time() - 1}
    with pytest.raises(oa.OAuthError):
        oa.server_authorization(db, S, server, fake.transport)
    assert server.status == "needs_auth"

    keyed = SimpleNamespace(id="k", auth_mode="header", auth_header="Bearer k")
    assert oa.server_authorization(db, S, keyed) == "Bearer k"


def test_two_runs_refresh_only_once(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    """Two runs need a fresh token at the same moment: only one may use the refresh token."""
    org_id = client.get("/api/auth/me").json()["org"]["id"]
    with dbmod.sessions()() as db:
        server = McpServer(org_id=org_id, name="N", slug="n", url=MCP, auth_mode="oauth", tools=[])
        server.oauth = {**_signed_in(fake), "expires_at": time.time() - 1}
        db.add(server)
        db.commit()
        server_id = server.id

    slow = fake.handle

    def handle(req: httpx.Request) -> httpx.Response:
        if str(req.url).endswith("/token"):
            time.sleep(0.2)  # make the two refreshes overlap
        return slow(req)

    transport = httpx.MockTransport(handle)
    results: list[str] = []

    def use() -> None:
        with dbmod.sessions()() as db:
            results.append(oa.server_authorization(db, S, db.get(McpServer, server_id), transport))

    threads = [threading.Thread(target=use) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == ["Bearer at-2", "Bearer at-2"]
    assert sum(r["grant_type"] == ["refresh_token"] for r in fake.token_requests) == 1
    with dbmod.sessions()() as db:
        assert db.get(McpServer, server_id).status == "ready"


def test_existing_mcp_table_gets_oauth_columns(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import create_engine, inspect

    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.exec_driver_sql("CREATE TABLE mcp_servers (id VARCHAR(36) PRIMARY KEY, name VARCHAR(80))")
    dbmod._add_missing_columns(eng)
    assert {"auth_mode", "oauth", "status"} <= {c["name"] for c in inspect(eng).get_columns("mcp_servers")}
