from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import db as dbmod
from app.api import routes
from app.config import Settings, get_settings
from app.db import Base

GH_TOKEN = "ghp_" + "B" * 36
CSRF = {"X-Requested-With": "switchboard"}
ADMIN = {"name": "Ada", "email": "ada@acme.test", "password": "correct horse battery"}


def github(req: httpx.Request) -> httpx.Response:
    if req.url.path == "/user":
        return httpx.Response(200, json={"login": "octo"})
    return httpx.Response(200, json={"ok": True, "channel": "C012345678", "ts": "1"})


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    monkeypatch.chdir(tmp_path)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(dbmod, "_engine", engine)
    monkeypatch.setattr(dbmod, "_Session", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(dbmod, "init_db", lambda url=None: engine)
    s = Settings(database_url="sqlite://", anthropic_api_key=None, app_secret_key="k-123456789")  # type: ignore[arg-type]
    get_settings.cache_clear()
    from app.api import auth, feed

    auth.reset_limiters()
    feed.clear_cache()
    for mod in (routes, dbmod, auth, feed):
        monkeypatch.setattr(mod, "get_settings", lambda: s, raising=False)
    import app.main as main

    monkeypatch.setattr(main, "get_settings", lambda: s)
    monkeypatch.setattr(routes, "TOOL_TRANSPORT", httpx.MockTransport(github))
    monkeypatch.setattr(routes, "_run_limiter", None)
    with TestClient(main.create_app(), headers=CSRF) as c:
        r = c.post("/api/auth/setup", json={**ADMIN, "org_name": "Acme"})
        assert r.status_code == 201, r.text
        yield c


def test_seeded_examples_and_health(client: TestClient) -> None:
    agents = client.get("/api/agents").json()
    assert {a["name"] for a in agents} >= {"Everyday assistant", "GitHub triage"}
    h = client.get("/api/health").json()
    assert h["mode"] == "demo" and "api_key" not in str(h).lower().replace("encryption_key_configured", "")


def test_connect_never_returns_secret(client: TestClient) -> None:
    r = client.put("/api/integrations/github/connection", json={"credentials": {"token": GH_TOKEN}})
    assert r.status_code == 200 and r.json()["identity"] == "@octo"
    listing = client.get("/api/integrations").text
    assert GH_TOKEN not in listing and "ghp_…BBBB" in listing
    # re-saving without re-entering the token keeps it
    assert client.put("/api/integrations/github/connection", json={"credentials": {}}).status_code == 200
    assert client.post("/api/integrations/github/test").json()["verified"] is True


@pytest.mark.parametrize(
    "body",
    [
        {"credentials": {"token": "x", "evil": "y"}},
        {"credentials": {}},  # missing required token
    ],
)
def test_connect_validation(client: TestClient, body: dict) -> None:  # type: ignore[type-arg]
    assert client.put("/api/integrations/github/connection", json=body).status_code == 422


def test_http_api_rejects_internal_base_url(client: TestClient) -> None:
    r = client.put("/api/integrations/http_api/connection", json={"config": {"base_url": "https://169.254.169.254"}})
    assert r.status_code == 422


def test_agent_validation(client: TestClient) -> None:
    base = {"name": "A", "model": "claude-sonnet-5-5", "tools": ["calculator"]}
    assert client.post("/api/agents", json=base).status_code == 201
    assert client.post("/api/agents", json={**base, "tools": ["rm_rf"]}).status_code == 422
    assert client.post("/api/agents", json={**base, "model": "gpt-x"}).status_code == 422
    assert client.post("/api/agents", json={**base, "auto_approve": ["calculator"]}).status_code == 422  # not a write tool
    assert client.post("/api/agents", json={**base, "unknown": 1}).status_code == 422


def test_run_with_demo_model(client: TestClient) -> None:
    agent = client.post("/api/agents", json={"name": "Calc", "model": "claude-sonnet-5-5", "tools": ["calculator"]}).json()
    run = client.post(f"/api/agents/{agent['id']}/runs", json={"input": "what is 6*7"}).json()
    r = client.get(f"/api/runs/{run['id']}").json()
    assert r["status"] == "completed" and "42" in r["output"] and r["is_demo"]
    kinds = [s["type"] for s in r["steps"]]
    assert kinds[:2] == ["user", "assistant"] and "tool_call" in kinds and "tool_result" in kinds


def test_approval_flow_over_api(client: TestClient) -> None:
    client.put("/api/integrations/slack/connection", json={"credentials": {"bot_token": "xoxb-1234567890-zzz"}})
    agent = client.post("/api/agents", json={"name": "S", "model": "claude-sonnet-5-5", "tools": ["slack_post_message"]}).json()
    run = client.post(f"/api/agents/{agent['id']}/runs", json={"input": 'post "Deploy done" to C012345678'}).json()
    r = client.get(f"/api/runs/{run['id']}").json()
    assert r["status"] == "awaiting_approval" and r["pending"][0]["name"] == "slack_post_message"
    assert client.post(f"/api/runs/{r['id']}/decisions", json={"decisions": {}}).status_code == 422
    d = client.post(f"/api/runs/{r['id']}/decisions", json={"decisions": {r["pending"][0]["id"]: True}})
    assert d.status_code == 202
    r = client.get(f"/api/runs/{run['id']}").json()
    assert r["status"] == "completed"
    assert client.post(f"/api/runs/{r['id']}/decisions", json={"decisions": {}}).status_code == 409


def test_unknown_ids(client: TestClient) -> None:
    assert client.get("/api/runs/not-a-uuid").status_code == 404
    assert client.get("/api/agents/00000000-0000-0000-0000-000000000000").status_code == 404
