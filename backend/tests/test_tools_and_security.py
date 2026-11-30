from __future__ import annotations

import socket
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.core.crypto import CredentialError, decrypt, encrypt, hint
from app.core.redact import redact
from app.core.ssrf import UnsafeURL, resolve_public, validate_base_url
from app.tools.base import ToolContext, ToolError
from app.tools.builtin import CalcInput, TimeInput, calculator, current_time
from app.tools.http_api import GetInput, http_get
from app.tools.slack import PostInput, post_message


@pytest.mark.parametrize("expr,result", [("1+2*3", 7), ("(2+3)**2", 25), ("10/4", 2.5), ("-5 % 3", 1)])
def test_calculator(settings: Settings, expr: str, result: float) -> None:
    assert calculator(ToolContext(settings, {}, {}), CalcInput(expression=expr))["result"] == result


@pytest.mark.parametrize("expr", ["__import__('os').system('id')", "a+1", "(1).__class__", "9**9**9", "1/0", "[1]*10"])
def test_calculator_rejects_unsafe(settings: Settings, expr: str) -> None:
    with pytest.raises(ToolError):
        calculator(ToolContext(settings, {}, {}), CalcInput(expression=expr))


def test_time(settings: Settings) -> None:
    assert current_time(ToolContext(settings, {}, {}), TimeInput(timezone="Europe/Oslo"))["timezone"] == "Europe/Oslo"
    with pytest.raises(ToolError):
        current_time(ToolContext(settings, {}, {}), TimeInput(timezone="Mars/Base"))


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.com",
        "https://127.0.0.1",
        "https://10.0.0.5/api",
        "https://169.254.169.254/latest",
        "https://[::1]/",
        "https://localhost/",
        "https://svc.internal/",
        "https://user:pw@api.example.com",
        "https://api.example.com/?x=1",
        "ftp://example.com",
        "https://0.0.0.0",
    ],
)
def test_ssrf_rejects(url: str) -> None:
    with pytest.raises(UnsafeURL):
        validate_base_url(url)


def test_ssrf_accepts_public() -> None:
    assert validate_base_url("https://API.example.com/v1/") == "https://api.example.com/v1"


def test_dns_rebinding_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(host: str, port: int, **kw: Any) -> list[Any]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    with pytest.raises(UnsafeURL):
        resolve_public("evil.example", 443)


def test_http_api_path_controls(settings: Settings) -> None:
    seen: list[httpx.Request] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"ok": True})

    ctx = ToolContext(
        settings, {"api_key": "k" * 20}, {"base_url": "https://api.example.com/v1", "allowed_paths": "/orders"}, httpx.MockTransport(h)
    )
    assert http_get(ctx, GetInput(path="/orders/1")) == {"ok": True}
    assert str(seen[0].url) == "https://api.example.com/v1/orders/1"
    assert seen[0].headers["authorization"] == "Bearer " + "k" * 20
    for bad in ["/admin", "/orders/../admin", "/orders//x"]:
        with pytest.raises(ToolError):
            http_get(ctx, GetInput(path=bad))
    with pytest.raises(ValueError):
        GetInput(path="https://evil.example/")  # absolute URLs never accepted
    bad_ctx = ToolContext(settings, {}, {"base_url": "https://169.254.169.254"}, httpx.MockTransport(h))
    with pytest.raises(ToolError):
        http_get(bad_ctx, GetInput(path="/latest"))


def test_slack_channel_allowlist(settings: Settings) -> None:
    ctx = ToolContext(
        settings,
        {"bot_token": "xoxb-1"},
        {"allowed_channels": "C012345678"},
        httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True, "channel": "C012345678", "ts": "1"})),
    )
    assert post_message(ctx, PostInput(channel_id="C012345678", text="hi"))["ts"] == "1"
    with pytest.raises(ToolError):
        post_message(ctx, PostInput(channel_id="C099999999", text="hi"))


def test_redirects_not_followed(settings: Settings) -> None:
    ctx = ToolContext(
        settings,
        {"api_key": ""},
        {"base_url": "https://api.example.com"},
        httpx.MockTransport(lambda r: httpx.Response(302, headers={"Location": "http://169.254.169.254/"})),
    )
    with pytest.raises(ToolError, match="Redirect"):
        http_get(ctx, GetInput(path="/x"))


def test_crypto_roundtrip(settings: Settings) -> None:
    token = encrypt(settings, {"token": "ghp_secret"})
    assert "ghp_secret" not in token
    assert decrypt(settings, token) == {"token": "ghp_secret"}
    other = Settings(app_secret_key="different-key-456")  # type: ignore[arg-type]
    with pytest.raises(CredentialError):
        decrypt(other, token)
    assert hint("ghp_abcdefghijklmnop") == "ghp_…mnop"


def test_production_requires_key() -> None:
    with pytest.raises(CredentialError):
        encrypt(Settings(environment="production", app_secret_key=None), {"a": "b"})


def test_redact() -> None:
    s = redact("x ghp_" + "a" * 36 + " xoxb-123456789012-abc Bearer abcdefghijklmnopqrstuvwxyz custom-secret-1", ["custom-secret-1"])
    assert "aaaa" not in s and "xoxb-1234" not in s and "abcdefghijklmnop" not in s and "custom-secret-1" not in s
