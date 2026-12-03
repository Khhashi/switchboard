"""Signing in to MCP servers with OAuth: finding the sign-in server, registering, PKCE."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.api import routes
from app.config import Settings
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
