"""Signing in to MCP servers with OAuth: finding the sign-in server, PKCE, tokens and the sign-in flow."""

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
from sqlalchemy import text

from app import db as dbmod
from app.api import routes
from app.config import Settings
from app.db import McpServer
from app.mcp import oauth as oa

from .test_accounts import _invite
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


def _connect(c: TestClient, f: FakeOAuth, **kw: Any) -> tuple[dict[str, Any], httpx.Response]:
    r = c.post("/api/mcp-servers", json={"name": "Notes", "url": MCP, "oauth": True, **kw})
    assert r.status_code == 201, r.text
    server = r.json()
    q = {k: v[0] for k, v in parse_qs(urlsplit(server["authorize_url"]).query).items()}
    code = f.sign_in(server["authorize_url"])
    back = c.get(f"/api/mcp-oauth/callback?state={q['state']}&code={code}", follow_redirects=False)
    return server, back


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


# --------------------------------------------------------------------------- the whole flow
def test_connect_with_sign_in(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    server, back = _connect(client, fake)
    assert server["status"] == "needs_auth" and server["auth_mode"] == "oauth"
    assert back.status_code == 303 and back.headers["location"] == "/app/integrations?mcp=connected&detail=Notes"
    s = next(x for x in client.get("/api/mcp-servers").json() if x["id"] == server["id"])
    assert s["status"] == "ready" and [t["original"] for t in s["tools"]] == ["search_docs", "create-ticket"]
    assert "at-1" not in json.dumps(client.get("/api/mcp-servers").json())  # tokens never leave the server
    with dbmod.sessions()() as db:
        raw = db.execute(text("SELECT oauth FROM mcp_servers")).scalar_one()
        assert "at-1" not in raw and "rt-1" not in raw  # encrypted at rest

    agent = client.post("/api/agents", json={"name": "N", "model": "claude-sonnet-5-5", "tools": ["mcp_notes__search_docs"]}).json()
    run = client.post(f"/api/agents/{agent['id']}/runs", json={"input": 'search_docs {"query": "x"}'}).json()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "completed"

    # the access token expires → refreshed (and rotated) before the next call
    with dbmod.sessions()() as db:
        row = db.query(McpServer).one()
        row.oauth = {**row.oauth, "expires_at": time.time() - 10}
        db.commit()
    run = client.post(f"/api/agents/{agent['id']}/runs", json={"input": 'search_docs {"query": "y"}'}).json()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "completed"
    assert fake.token_requests[-1]["grant_type"] == ["refresh_token"] and fake.valid_tokens == {"at-2"}

    # the refresh token is revoked → the server needs a new sign-in, and tools report that
    fake.refresh_tokens.clear()
    with dbmod.sessions()() as db:
        row = db.query(McpServer).one()
        row.oauth = {**row.oauth, "expires_at": time.time() - 10}
        db.commit()
    run = client.post(f"/api/agents/{agent['id']}/runs", json={"input": 'search_docs {"query": "z"}'}).json()
    steps = client.get(f"/api/runs/{run['id']}").json()["steps"]
    assert any("not connected" in s.get("output", "") for s in steps if s["type"] == "tool_result")
    assert client.get("/api/mcp-servers").json()[0]["status"] == "needs_auth"
    assert client.post(f"/api/mcp-servers/{server['id']}/refresh").status_code == 409

    # Reconnect
    url = client.post(f"/api/mcp-servers/{server['id']}/connect").json()["authorize_url"]
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    back = client.get(f"/api/mcp-oauth/callback?state={q['state']}&code={fake.sign_in(url)}", follow_redirects=False)
    assert back.headers["location"].startswith("/app/integrations?mcp=connected")
    assert {"mcp.added", "mcp.connected"} <= {e["action"] for e in client.get("/api/org/audit").json()}


def test_callback_rejects_bad_state(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    r = client.post("/api/mcp-servers", json={"name": "Notes", "url": MCP, "oauth": True}).json()
    state = parse_qs(urlsplit(r["authorize_url"]).query)["state"][0]
    code = fake.sign_in(r["authorize_url"])

    def back(c: TestClient, q: str) -> str:
        return c.get(f"/api/mcp-oauth/callback?{q}", follow_redirects=False).headers["location"]

    assert "mcp=error" in back(client, f"state=made-up&code={code}")
    # another admin of the same organisation can't finish someone else's sign-in
    other = _invite(client, "admin2@acme.test", "admin")
    assert "mcp=error" in back(other, f"state={state}&code={code}")
    # signed out → to the sign-in page
    anon = TestClient(client.app)
    assert back(anon, f"state={state}&code={code}").startswith("/login")
    # the service refused
    assert "refused" in back(client, f"state={state}&error=access_denied")
    # single use: the state is gone now
    assert "expired" in back(client, f"state={state}&code={code}")


def test_wrong_code_and_client_id(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    r = client.post("/api/mcp-servers", json={"name": "Notes", "url": MCP, "oauth": True}).json()
    state = parse_qs(urlsplit(r["authorize_url"]).query)["state"][0]
    loc = client.get(f"/api/mcp-oauth/callback?state={state}&code=stolen", follow_redirects=False).headers["location"]
    assert "mcp=error" in loc and "refused" in loc

    # a service without dynamic registration needs a client ID
    del fake.as_meta["registration_endpoint"]
    r2 = client.post("/api/mcp-servers", json={"name": "Notes2", "url": MCP, "oauth": True})
    assert r2.status_code == 502 and "client ID" in r2.json()["detail"]
    _, back = _connect(client, fake, client_id="my-client", client_secret="shh")
    assert "mcp=connected" in back.headers["location"]
    assert fake.token_requests[-1]["client_id"] == ["my-client"]


def test_sign_in_is_kept_when_tool_list_fails(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    real = fake.handle

    def broken_tools(req: httpx.Request) -> httpx.Response:
        if str(req.url).startswith(MCP) and req.method == "POST" and b"tools/list" in req.content:
            return httpx.Response(500)
        return real(req)

    fake.transport.handler = broken_tools  # type: ignore[attr-defined]
    server, back = _connect(client, fake)
    assert "mcp=error" in back.headers["location"] and "Refresh" in back.headers["location"]
    s = client.get("/api/mcp-servers").json()[0]
    assert s["status"] == "ready" and s["tools"] == []  # still signed in

    fake.transport.handler = real  # type: ignore[attr-defined]
    r = client.post(f"/api/mcp-servers/{server['id']}/refresh")
    assert r.status_code == 200 and len(r.json()["tools"]) == 2


def test_old_sign_ins_are_cleaned_up(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    from datetime import timedelta

    from app.core.retention import purge
    from app.db import OAuthState, now

    client.post("/api/mcp-servers", json={"name": "Notes", "url": MCP, "oauth": True})
    with dbmod.sessions()() as db:
        assert purge(db)["sign_ins"] == 0  # still fresh
        assert purge(db, now() + timedelta(minutes=11))["sign_ins"] == 1
        assert db.query(OAuthState).count() == 0


def test_only_admins(client: TestClient, fake: FakeOAuth) -> None:  # noqa: F811
    server, _ = _connect(client, fake)
    approver = _invite(client, "ap@acme.test", "approver")
    assert approver.post("/api/mcp-servers", json={"name": "X", "url": MCP, "oauth": True}).status_code == 403
    assert approver.post(f"/api/mcp-servers/{server['id']}/connect").status_code == 403
