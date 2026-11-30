"""Power BI / Tableau data feed: keys, isolation, OData, CSV and source failures."""

from __future__ import annotations

import base64
import xml.etree.ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.api import routes
from app.core.passwords import token_hash
from app.db import FeedKey, Organization
from app.tools.base import TOKENS

from .test_accounts import _invite, _slack_run
from .test_api import CSRF, client  # noqa: F401  (fixture)


def _auth(key: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"powerbi:{key}".encode()).decode()}


def _key(c: TestClient, name: str = "Power BI") -> str:
    r = c.post("/api/org/feed-keys", json={"name": name})
    assert r.status_code == 201, r.text
    return str(r.json()["key"])


@pytest.fixture
def anon(client: TestClient) -> TestClient:  # noqa: F811
    return TestClient(client.app)  # no session cookie, no CSRF header — like Power BI


def test_feed_requires_a_key_not_a_session(client: TestClient, anon: TestClient) -> None:  # noqa: F811
    r = client.get("/api/feed/odata/Invoices")  # signed-in browser session is not enough
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")
    assert anon.get("/api/feed/odata/Invoices", headers=_auth("sbf_wrong")).status_code == 401
    assert anon.get("/api/feed/odata/Invoices", headers=_auth("not-a-feed-key")).status_code == 401


def test_only_admins_manage_keys_and_key_is_shown_once(client: TestClient) -> None:  # noqa: F811
    key = _key(client)
    assert key.startswith("sbf_") and len(key) > 40
    listed = client.get("/api/org/feed-keys").json()
    assert "key" not in listed["keys"][0] and listed["keys"][0]["prefix"] == key[:8]
    member = _invite(client, "mo@acme.test", "member")
    assert member.post("/api/org/feed-keys", json={"name": "x"}).status_code == 403
    with dbmod.sessions()() as db:  # only the hash is stored
        assert db.query(FeedKey).filter(FeedKey.key_hash == token_hash(key)).count() == 1
        assert db.query(FeedKey).filter(FeedKey.key_hash == key).count() == 0


def test_odata_service_metadata_and_demo_rows(client: TestClient, anon: TestClient) -> None:  # noqa: F811
    h = _auth(_key(client))
    svc = anon.get("/api/feed/odata", headers=h)
    assert svc.headers["odata-version"] == "4.0"
    assert {s["name"] for s in svc.json()["value"]} >= {"Customers", "Invoices", "Runs", "Approvals", "Sources"}
    meta = anon.get("/api/feed/odata/$metadata", headers=h)
    root = ET.fromstring(meta.text)  # noqa: S314 - our own generated document
    ns = {"e": "http://docs.oasis-open.org/odata/ns/edm"}
    inv = root.find(".//e:EntityType[@Name='Invoice']", ns)
    assert inv is not None and inv.find("e:Property[@Name='Amount']", ns).get("Type") == "Edm.Decimal"  # type: ignore[union-attr]
    body = anon.get("/api/feed/odata/Invoices?$top=5&$skip=2&$count=true", headers=h).json()
    assert body["@odata.context"].endswith("$metadata#Invoices")
    assert body["@odata.count"] == 120 and len(body["value"]) == 5
    assert {r["Source"] for r in body["value"]} == {"Demo"}
    assert anon.get("/api/feed/odata/Sources", headers=h).json()["value"][0]["Id"] == "demo_ledger"
    assert anon.get("/api/feed/odata/Secrets", headers=h).status_code == 404


def test_real_source_replaces_demo_and_failures_are_isolated(client: TestClient, anon: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    state = {"fiken_up": True}

    def h(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.fiken.no":
            if not state["fiken_up"]:
                return httpx.Response(503)
            if req.url.path == "/api/v2/companies":
                return httpx.Response(200, json=[{"slug": "acme", "name": "Acme AS"}])
            if req.url.path.endswith("/invoices"):
                return httpx.Response(
                    200, json=[{"invoiceId": 1, "invoiceNumber": 7, "issueDate": "2026-11-01", "gross": 50000, "settled": False}]
                )
            return httpx.Response(200, json=[{"contactId": 3, "name": '=HYPERLINK("http://x")', "email": "k@acme.no"}])
        if req.url.host == "api.hubapi.com":
            return httpx.Response(200, json={"results": [{"id": "9", "properties": {"dealname": "Stor avtale", "amount": "250000"}}]})
        return httpx.Response(404)

    monkeypatch.setattr(routes, "TOOL_TRANSPORT", httpx.MockTransport(h))
    TOKENS.clear()
    hdr = _auth(_key(client))
    client.put("/api/integrations/fiken/connection", json={"credentials": {"api_token": "t"}, "config": {"company_slug": "acme"}})
    client.put("/api/integrations/hubspot/connection", json={"credentials": {"access_token": "pat"}})
    inv = anon.get("/api/feed/odata/Invoices", headers=hdr).json()["value"]
    assert [(r["Source"], r["Amount"], r["Paid"]) for r in inv] == [("Fiken", 500.0, False)]  # demo rows gone
    assert anon.get("/api/feed/odata/Deals", headers=hdr).json()["value"][0]["Amount"] == 250000.0
    csv = anon.get("/api/feed/csv/Customers.csv", headers=hdr)
    assert csv.text.startswith("﻿Id,Source,") and "'=HYPERLINK" in csv.text  # formula neutralised
    state["fiken_up"] = False
    client.put("/api/integrations/fiken/connection", json={"config": {"company_slug": "acme"}})  # re-save → cache cleared
    sources = {s["Id"]: s for s in anon.get("/api/feed/odata/Sources", headers=hdr).json()["value"]}
    assert sources["fiken"]["Status"] == "error" and sources["hubspot"]["Status"] == "ok"
    assert anon.get("/api/feed/odata/Deals", headers=hdr).status_code == 200  # HubSpot still served


def test_runs_and_approvals_are_per_organisation(client: TestClient, anon: TestClient) -> None:  # noqa: F811
    run = _slack_run(client)
    client.post(f"/api/runs/{run['id']}/decisions", json={"decisions": {run["pending"][0]["id"]: True}})
    hdr = _auth(_key(client))
    runs = anon.get("/api/feed/odata/Runs", headers=hdr).json()["value"]
    assert any(r["Id"] == run["id"] and r["Approvals"] == 1 for r in runs)
    appr = anon.get("/api/feed/odata/Approvals", headers=hdr).json()["value"]
    assert appr[0]["Tool"] == "slack_post_message" and appr[0]["By"] == "ada@acme.test"
    # a key for another company sees none of it
    with dbmod.sessions()() as db:
        other = Organization(name="Globex")
        db.add(other)
        db.flush()
        db.add(FeedKey(org_id=other.id, name="g", key_hash=token_hash("sbf_globex_key_1234567890"), prefix="sbf_glob", created_by="eve"))
        db.commit()
    assert anon.get("/api/feed/odata/Runs", headers=_auth("sbf_globex_key_1234567890")).json()["value"] == []


def test_revoked_key_stops_working(client: TestClient, anon: TestClient) -> None:  # noqa: F811
    key = _key(client)
    assert anon.get("/api/feed/odata/Runs", headers=_auth(key)).status_code == 200
    kid = client.get("/api/org/feed-keys").json()["keys"][0]["id"]
    assert client.delete(f"/api/org/feed-keys/{kid}").status_code == 204
    assert anon.get("/api/feed/odata/Runs", headers=_auth(key)).status_code == 401
    actions = [e["action"] for e in client.get("/api/org/audit").json()]
    assert "feed.key_created" in actions and "feed.key_revoked" in actions


def test_csrf_header_still_required_for_key_management(client: TestClient) -> None:  # noqa: F811
    bare = TestClient(client.app)
    bare.cookies = client.cookies
    assert bare.post("/api/org/feed-keys", json={"name": "x"}).status_code == 403
    assert CSRF
