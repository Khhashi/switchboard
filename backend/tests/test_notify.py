"""Approval notifications: settings, delivery formats, privacy and SSRF rules."""

from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.api import routes
from app.config import Settings
from app.core.notify import NotifyError, build_request, notify_approval, send
from app.core.ssrf import UnsafeURL, validate_webhook_url
from tests.test_accounts import _invite
from tests.test_api import client  # noqa: F401  (fixture)

HOOK = "https://hooks.slack.com/services/T000/B000/secretpart"


class Recorder:
    def __init__(self, status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.status = status
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        return httpx.Response(self.status, text="ok")


@pytest.fixture
def hook(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()
    monkeypatch.setattr(routes, "NOTIFY_TRANSPORT", rec.transport)
    return rec


def _wait_for(pred, timeout: float = 5.0) -> None:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


# --------------------------------------------------------------------------- URL rules
@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.slack.com/x",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://169.254.169.254/latest",
        "https://user:pw@hooks.slack.com/x",
        "https://printer.local/x",
        "https://hooks.slack.com/x#frag",
    ],
)
def test_unsafe_webhook_urls_rejected(url: str) -> None:
    with pytest.raises(UnsafeURL):
        validate_webhook_url(url)


def test_webhook_url_keeps_path_and_query() -> None:
    url = "https://prod.westeurope.logic.azure.com/workflows/abc/triggers/manual/paths/invoke?api-version=1&sig=XYZ"
    assert validate_webhook_url(url) == url
    assert validate_webhook_url("https://Hooks.Slack.com/services/A/B/C") == "https://hooks.slack.com/services/A/B/C"


# --------------------------------------------------------------------------- formats
def test_formats() -> None:
    kw = {"title": "Approval needed", "text": "hello", "link": "https://x.test/app/runs/1", "data": {"event": "e"}}
    assert build_request("slack", **kw)[2] == {"text": "hello"}
    assert build_request("discord", **kw)[2] == {"content": "hello", "allowed_mentions": {"parse": []}}
    headers, raw, body = build_request("ntfy", **kw)
    assert raw == b"hello" and body is None and headers["Click"] == kw["link"]
    assert build_request("json", **kw)[2] == {"event": "e"}
    with pytest.raises(NotifyError):
        build_request("fax", **kw)


def test_send_reports_failures() -> None:
    s = Settings(app_secret_key="k-123456789")  # type: ignore[arg-type]
    kw = {"title": "t", "text": "x", "link": "l", "data": {}}
    with pytest.raises(NotifyError, match="HTTP 404"):
        send(s, HOOK, "slack", transport=Recorder(404).transport, **kw)
    with pytest.raises(NotifyError, match="Private|loopback"):
        send(s, "https://127.0.0.1/x", "slack", transport=Recorder().transport, **kw)
    # notify_approval swallows errors (a broken webhook must never break a run)
    assert (
        notify_approval(s, url=HOOK, fmt="slack", org_name="o", agent_name="a", run_id="r", tools=["t"], transport=Recorder(500).transport)
        is False
    )
    assert notify_approval(s, url=None, fmt="slack", org_name="o", agent_name="a", run_id="r", tools=[]) is False


# --------------------------------------------------------------------------- API
def test_settings_never_return_the_url(client: TestClient, hook: Recorder) -> None:  # noqa: F811
    assert client.get("/api/org/notifications").json()["enabled"] is False
    r = client.put("/api/org/notifications", json={"url": HOOK, "format": "slack"})
    assert r.status_code == 200, r.text
    assert r.json() == {"enabled": True, "format": "slack", "host": "hooks.slack.com", "formats": ["slack", "discord", "ntfy", "json"]}
    assert "secretpart" not in client.get("/api/org/notifications").text
    assert "secretpart" not in client.get("/api/org/audit").text

    # change format without re-entering the URL
    assert client.put("/api/org/notifications", json={"format": "json"}).json()["format"] == "json"
    assert client.put("/api/org/notifications", json={"url": "https://10.1.1.1/x"}).status_code == 422
    assert client.put("/api/org/notifications", json={"url": HOOK, "format": "fax"}).status_code == 422

    assert client.post("/api/org/notifications/test").json() == {"delivered": True}
    assert json.loads(hook.requests[-1].content)["event"] == "test"

    assert client.put("/api/org/notifications", json={"enabled": False}).json()["enabled"] is False
    assert client.post("/api/org/notifications/test").status_code == 400


def test_only_admins_manage_notifications(client: TestClient) -> None:  # noqa: F811
    approver = _invite(client, "ap@acme.test", "approver")
    assert approver.get("/api/org/notifications").status_code == 403
    assert approver.put("/api/org/notifications", json={"url": HOOK}).status_code == 403


def test_waiting_run_sends_notification_without_details(client: TestClient, hook: Recorder) -> None:  # noqa: F811
    client.put("/api/org/notifications", json={"url": HOOK, "format": "json"})
    client.put("/api/integrations/slack/connection", json={"credentials": {"bot_token": "xoxb-1234567890-zzz"}})
    agent = client.post("/api/agents", json={"name": "Reminders", "model": "claude-sonnet-5-5", "tools": ["slack_post_message"]}).json()
    secret_text = "Kari Nordmann owes 12345 kr"
    run = client.post(f"/api/agents/{agent['id']}/runs", json={"input": f'post "{secret_text}" to C012345678'}).json()
    _wait_for(lambda: client.get(f"/api/runs/{run['id']}").json()["status"] != "running")
    status = client.get(f"/api/runs/{run['id']}").json()["status"]
    assert status == "awaiting_approval", status

    assert len(hook.requests) == 1
    sent = hook.requests[0].content.decode()
    payload = json.loads(sent)
    assert payload["event"] == "approval.requested" and payload["run_id"] == run["id"]
    assert payload["url"].endswith(f"/app/runs/{run['id']}")
    assert payload["agent"] == "Reminders" and payload["actions"] == ["slack_post_message"]
    assert "Kari" not in sent and "12345" not in sent  # arguments stay behind the login


def test_old_database_gets_new_columns(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app import db as dbmod

    path = tmp_path / "old.db"
    eng = create_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        c.exec_driver_sql(
            "CREATE TABLE organizations (id VARCHAR(36) PRIMARY KEY, name VARCHAR(120), retention_days INTEGER, created_at DATETIME)"
        )
    dbmod._add_missing_columns(eng)
    cols = {c["name"] for c in inspect(eng).get_columns("organizations")}
    assert {"notify_url", "notify_format"} <= cols
    dbmod._add_missing_columns(eng)  # idempotent
