"""Accounts, isolation between organisations, roles, CSRF, encryption at rest and retention."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import db as dbmod
from app.core.passwords import hash_password
from app.core.retention import purge
from app.db import Agent, AuditEvent, Membership, Organization, Run, User, now

from .test_api import ADMIN, CSRF, client  # noqa: F401  (fixture)

PW = "another long password"


def _new_client(c: TestClient) -> TestClient:
    return TestClient(c.app, headers=CSRF)


def _invite(c: TestClient, email: str, role: str) -> TestClient:
    tok = c.post("/api/org/invites", json={"email": email, "role": role}).json()["token"]
    other = _new_client(c)
    assert other.get(f"/api/auth/invite?token={tok}").json()["role"] == role
    assert other.post("/api/auth/accept-invite", json={"token": tok, "name": role.title(), "password": PW}).status_code == 201
    # one-time use
    assert _new_client(c).post("/api/auth/accept-invite", json={"token": tok, "name": "X", "password": PW}).status_code == 404
    return other


def _slack_run(c: TestClient) -> dict:  # type: ignore[type-arg]
    c.put("/api/integrations/slack/connection", json={"credentials": {"bot_token": "xoxb-1234567890-zzz"}})
    agent = c.post("/api/agents", json={"name": "S", "model": "claude-sonnet-5-5", "tools": ["slack_post_message"]}).json()
    run = c.post(f"/api/agents/{agent['id']}/runs", json={"input": 'post "Kunde Kari Nilsen" to C012345678'}).json()
    return c.get(f"/api/runs/{run['id']}").json()  # type: ignore[no-any-return]


def test_everything_requires_sign_in(client: TestClient) -> None:  # noqa: F811
    anon = TestClient(client.app, headers=CSRF)
    for path in ["/api/health", "/api/agents", "/api/runs", "/api/integrations", "/api/auth/me", "/api/org/members"]:
        assert anon.get(path).status_code == 401, path
    assert anon.post("/api/agents", json={}).status_code == 401
    assert anon.get("/api/auth/state").json()["needs_setup"] is False


def test_cookie_is_httponly_and_setup_runs_once(client: TestClient) -> None:  # noqa: F811
    c = _new_client(client)
    r = c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.post("/api/auth/setup", json={**ADMIN, "org_name": "Evil"}).status_code == 409


def test_csrf_header_required_for_writes(client: TestClient) -> None:  # noqa: F811
    no_header = TestClient(client.app)
    no_header.cookies = client.cookies
    assert no_header.get("/api/agents").status_code == 200
    assert no_header.post("/api/agents", json={"name": "A", "model": "claude-sonnet-5-5"}).status_code == 403
    assert no_header.post("/api/auth/login", json={"email": "a@b.co", "password": "x"}).status_code == 403
    assert no_header.post("/api/auth/setup", json={}).status_code == 403  # checked before body validation
    assert no_header.put("/api/integrations/github/connection", json={}).status_code == 403


def test_wrong_password_and_rate_limit(client: TestClient) -> None:  # noqa: F811
    c = _new_client(client)
    codes = [c.post("/api/auth/login", json={"email": ADMIN["email"], "password": "wrong password!"}).status_code for _ in range(11)]
    assert codes[0] == 401 and codes[-1] == 429
    assert c.post("/api/auth/login", json={"email": "nobody@acme.test", "password": "x"}).status_code in (401, 429)


def test_logout_revokes_session_server_side(client: TestClient) -> None:  # noqa: F811
    stolen = dict(client.cookies)
    assert client.post("/api/auth/logout").status_code == 204
    thief = TestClient(client.app, headers=CSRF, cookies=stolen)
    assert thief.get("/api/agents").status_code == 401


def test_organisations_cannot_see_each_other(client: TestClient) -> None:  # noqa: F811
    run = _slack_run(client)
    mine = client.get("/api/agents").json()[0]["id"]
    with dbmod.sessions()() as db:  # a second company on the same server
        org = Organization(name="Globex")
        u = User(email="eve@globex.test", name="Eve", password_hash=hash_password(PW))
        db.add_all([org, u])
        db.flush()
        db.add_all(
            [Membership(org_id=org.id, user_id=u.id, role="admin"), Agent(org_id=org.id, name="G", model="claude-sonnet-5-5", tools=[])]
        )
        db.commit()
    eve = _new_client(client)
    assert eve.post("/api/auth/login", json={"email": "eve@globex.test", "password": PW}).status_code == 200
    assert [a["name"] for a in eve.get("/api/agents").json()] == ["G"]
    assert eve.get("/api/runs").json() == []
    assert eve.get(f"/api/runs/{run['id']}").status_code == 404
    assert eve.get(f"/api/agents/{mine}").status_code == 404
    assert eve.post(f"/api/agents/{mine}/runs", json={"input": "hi"}).status_code == 404
    assert eve.post(f"/api/runs/{run['id']}/decisions", json={"decisions": {}}).status_code == 404
    slack = next(i for i in eve.get("/api/integrations").json() if i["id"] == "slack")
    assert slack["connected"] is False  # Acme's Slack token is not Globex's
    assert all(m["email"] != ADMIN["email"] for m in eve.get("/api/org/members").json()["members"])


def test_roles(client: TestClient) -> None:  # noqa: F811
    run = _slack_run(client)
    member = _invite(client, "mo@acme.test", "member")
    approver = _invite(client, "ap@acme.test", "approver")
    call = run["pending"][0]["id"]
    # members can read and run, but not approve or change setup
    assert member.get(f"/api/runs/{run['id']}").status_code == 200
    assert member.post(f"/api/runs/{run['id']}/decisions", json={"decisions": {call: True}}).status_code == 403
    assert member.post("/api/agents", json={"name": "A", "model": "claude-sonnet-5-5"}).status_code == 403
    assert member.put("/api/integrations/github/connection", json={"credentials": {"token": "x"}}).status_code == 403
    assert member.post("/api/org/invites", json={"email": "z@acme.test", "role": "admin"}).status_code == 403
    assert approver.post("/api/agents", json={"name": "A", "model": "claude-sonnet-5-5"}).status_code == 403
    assert approver.post(f"/api/runs/{run['id']}/decisions", json={"decisions": {call: True}}).status_code == 202
    done = client.get(f"/api/runs/{run['id']}").json()
    assert done["status"] == "completed"
    assert any(s["type"] == "approval" and s["by"] == "ap@acme.test" for s in done["steps"])
    actions = [e["action"] for e in client.get("/api/org/audit").json()]
    assert "action.approved" in actions and "member.invited" in actions
    assert approver.get("/api/org/audit").status_code == 403


def test_last_admin_is_protected(client: TestClient) -> None:  # noqa: F811
    me = client.get("/api/auth/me").json()["user"]["id"]
    assert client.put(f"/api/org/members/{me}", json={"role": "member"}).status_code == 409
    assert client.delete(f"/api/org/members/{me}").status_code == 409


def test_removed_member_loses_access(client: TestClient) -> None:  # noqa: F811
    member = _invite(client, "mo@acme.test", "member")
    uid = next(m["id"] for m in client.get("/api/org/members").json()["members"] if m["email"] == "mo@acme.test")
    assert client.delete(f"/api/org/members/{uid}").status_code == 204
    assert member.get("/api/agents").status_code == 401


def test_run_logs_and_credentials_are_encrypted_at_rest(client: TestClient) -> None:  # noqa: F811
    run = _slack_run(client)
    assert "Kari Nilsen" in run["input"]
    with dbmod.sessions()() as db:
        raw = db.execute(text("SELECT input, steps, messages FROM runs WHERE id = :i"), {"i": run["id"]}).one()
        creds = db.execute(text("SELECT credentials_enc FROM connections")).scalars().all()
    blob = " ".join(map(str, raw)) + " ".join(creds)
    assert "Kari" not in blob and "xoxb-1234567890" not in blob
    assert all(str(v).startswith("gAAAA") for v in raw)  # Fernet tokens


def test_retention_deletes_old_runs(client: TestClient) -> None:  # noqa: F811
    run = _slack_run(client)
    with dbmod.sessions()() as db:
        r = db.get(Run, run["id"])
        assert r is not None
        r.created_at = now() - timedelta(days=31)
        db.commit()
        assert purge(db)["runs"] == 1
        assert db.get(Run, run["id"]) is None
    # shortening the period purges immediately; admins can also wipe everything
    _slack_run(client)
    assert client.put("/api/org", json={"name": "Acme", "retention_days": 7}).json()["org"]["retention_days"] == 7
    assert client.delete("/api/org/runs").status_code == 204
    assert client.get("/api/runs").json() == []
    with dbmod.sessions()() as db:
        assert db.scalars(select(AuditEvent).where(AuditEvent.action == "runs.deleted_all")).first()


def test_password_change_signs_out_other_sessions(client: TestClient) -> None:  # noqa: F811
    laptop = _new_client(client)
    laptop.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]})
    r = client.put("/api/auth/password", json={"current_password": ADMIN["password"], "new_password": "short"})
    assert r.status_code == 422
    r = client.put("/api/auth/password", json={"current_password": ADMIN["password"], "new_password": PW})
    assert r.status_code == 200
    assert laptop.get("/api/agents").status_code == 401
    assert client.get("/api/agents").status_code == 200


def test_setup_token_and_secure_cookie_in_production(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import app.main as main
    from app.api import auth, routes
    from app.config import Settings
    from app.db import Base

    monkeypatch.chdir(tmp_path)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(dbmod, "_Session", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(dbmod, "init_db", lambda url=None: engine)
    s = Settings(environment="production", app_secret_key="k-123456789", setup_token="let-me-in-please")  # type: ignore[arg-type]
    for mod in (routes, dbmod, auth, main):
        monkeypatch.setattr(mod, "get_settings", lambda: s, raising=False)
    auth.reset_limiters()
    with TestClient(main.create_app(), headers=CSRF) as c:
        assert c.get("/api/auth/state").json()["setup_token_required"] is True
        assert c.post("/api/auth/setup", json={**ADMIN, "org_name": "A", "setup_token": "nope"}).status_code == 403
        r = c.post("/api/auth/setup", json={**ADMIN, "org_name": "A", "setup_token": "let-me-in-please"})
        assert r.status_code == 201 and "secure" in r.headers["set-cookie"].lower()


def test_old_database_without_accounts_is_refused(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import sqlite3

    import pytest

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE agents (id TEXT PRIMARY KEY, name TEXT)")
    con.commit()
    con.close()
    with pytest.raises(dbmod.SchemaError):
        dbmod.init_db(f"sqlite:///{path}")
