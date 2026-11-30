"""Accounting and CRM integrations against simulated APIs (no network)."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from app.config import Settings
from app.tools import fiken, hubspot, poweroffice, tripletex, unimicro, visma
from app.tools.base import TOKENS, ToolContext, ToolError
from app.tools.demo_ledger import DEMO_LEDGER

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def _fresh_tokens() -> Iterator[None]:
    TOKENS.clear()
    yield
    TOKENS.clear()


def ctx(settings: Settings, handler: Handler, creds: dict[str, Any], config: dict[str, Any] | None = None, **kw: Any) -> ToolContext:
    return ToolContext(settings, creds, config or {}, httpx.MockTransport(handler), **kw)


def basic(req: httpx.Request) -> str:
    return base64.b64decode(req.headers["authorization"].split()[1]).decode()


# ----------------------------------------------------------------------- Tripletex
def test_tripletex_session_basic_auth_cache_and_feed(settings: Settings) -> None:
    calls: list[str] = []

    def h(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}")
        assert req.url.host == "api-test.tripletex.tech"
        if req.url.path.endswith("/token/session/:create"):
            assert req.method == "PUT"
            assert req.url.params["consumerToken"] == "ct" and req.url.params["employeeToken"] == "et"
            return httpx.Response(200, json={"value": {"token": "sess"}})
        assert basic(req) == "0:sess"
        if req.url.path == "/v2/customer":
            return httpx.Response(
                200, json={"values": [{"id": 7, "name": "Acme", "email": "a@acme.no", "organizationNumber": "912345678"}]}
            )
        if req.url.path == "/v2/invoice":
            assert "invoiceDateFrom" in req.url.params and "invoiceDateTo" in req.url.params
            inv = {
                "id": 1,
                "invoiceNumber": 10,
                "invoiceDate": "2026-11-01",
                "invoiceDueDate": "2026-11-15",
                "amount": 1250,
                "amountOutstanding": 0,
            }
            return httpx.Response(200, json={"values": [{**inv, "customer": {"name": "Acme"}, "currency": {"code": "NOK"}}]})
        return httpx.Response(404)

    c = ctx(settings, h, {"consumer_token": "ct", "employee_token": "et"}, {"environment": "test"})
    assert tripletex.list_customers(c, tripletex.CustomersInput())[0]["name"] == "Acme"
    rows = tripletex.feed_invoices(c)
    assert rows[0] == {
        "Id": "Tripletex:1",
        "Source": "Tripletex",
        "ExternalId": "1",
        "InvoiceNumber": "10",
        "CustomerName": "Acme",
        "IssueDate": "2026-11-01",
        "DueDate": "2026-11-15",
        "Amount": 1250.0,
        "Outstanding": 0.0,
        "Currency": "NOK",
        "Paid": True,
    }
    assert calls.count("PUT /v2/token/session/:create") == 1  # session token reused


def test_tripletex_create_customer_marks_as_customer(settings: Settings) -> None:
    def h(req: httpx.Request) -> httpx.Response:
        if req.method == "PUT":
            return httpx.Response(200, json={"value": {"token": "s"}})
        body = json.loads(req.content)
        assert body == {"name": "Nye AS", "isCustomer": True, "organizationNumber": "999888777"}
        return httpx.Response(201, json={"value": {"id": 9, "name": "Nye AS", "customerNumber": 10009}})

    c = ctx(settings, h, {"consumer_token": "c", "employee_token": "e"})
    out = tripletex.create_customer(c, tripletex.CreateCustomerInput(name="Nye AS", organization_number="999888777"))
    assert out["id"] == 9
    assert tripletex.TRIPLETEX.tools[2].writes is True


# ----------------------------------------------------------------------- Fiken
def test_fiken_amounts_in_ore_and_settled(settings: Settings) -> None:
    def h(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer ft"
        assert req.url.path.startswith("/api/v2/companies/acme-as/")
        rows = [
            {
                "invoiceId": 1,
                "invoiceNumber": 1,
                "issueDate": "2026-10-01",
                "dueDate": "2026-10-15",
                "gross": 125000,
                "settled": True,
                "customer": {"name": "A"},
            },
            {
                "invoiceId": 2,
                "invoiceNumber": 2,
                "issueDate": "2026-11-01",
                "dueDate": "2026-11-15",
                "gross": 9950,
                "settled": False,
                "customer": {"name": "B"},
            },
        ]
        return httpx.Response(200, json=rows)

    rows = fiken.feed_invoices(ctx(settings, h, {"api_token": "ft"}, {"company_slug": "acme-as"}))
    assert [(r["Amount"], r["Outstanding"], r["Paid"]) for r in rows] == [(1250.0, 0.0, True), (99.5, 99.5, False)]


def test_fiken_rejects_bad_slug(settings: Settings) -> None:
    c = ctx(settings, lambda r: httpx.Response(200, json=[]), {"api_token": "t"}, {"company_slug": "../../admin"})
    with pytest.raises(ToolError, match="company slug"):
        fiken.list_contacts(c, fiken.ContactsInput())


def test_fiken_create_contact(settings: Settings) -> None:
    def h(req: httpx.Request) -> httpx.Response:
        assert json.loads(req.content) == {"name": "Kari AS", "customer": True, "email": "k@kari.no"}
        return httpx.Response(201, headers={"Location": "https://api.fiken.no/api/v2/companies/x/contacts/5"})

    out = fiken.create_contact(
        ctx(settings, h, {"api_token": "t"}, {"company_slug": "x"}), fiken.CreateContactInput(name="Kari AS", email="k@kari.no")
    )
    assert out["created"] and out["location"].endswith("/5")


# ----------------------------------------------------------------------- PowerOffice
def test_poweroffice_token_headers_and_mapping(settings: Settings) -> None:
    def h(req: httpx.Request) -> httpx.Response:
        assert req.headers["ocp-apim-subscription-key"] == "sub"
        if req.url.path == "/Demo/OAuth/Token":
            assert basic(req) == "app:cli"
            assert parse_qs(req.content.decode()) == {"grant_type": ["client_credentials"]}
            return httpx.Response(200, json={"access_token": "at", "expires_in": 1200})
        assert req.headers["authorization"] == "Bearer at"
        assert req.url.path == "/Demo/v2/OutgoingInvoices"
        return httpx.Response(
            200, json=[{"Id": 5, "InvoiceNo": 55, "CustomerName": "C", "InvoiceDate": "2026-09-01T00:00:00", "TotalAmount": 100}]
        )

    c = ctx(settings, h, {"application_key": "app", "client_key": "cli", "subscription_key": "sub"}, {"environment": "demo"})
    row = poweroffice.feed_invoices(c)[0]
    assert (row["InvoiceNumber"], row["IssueDate"], row["Amount"]) == ("55", "2026-09-01", 100.0)


# ----------------------------------------------------------------------- Visma
def test_visma_rotates_and_persists_refresh_token(settings: Settings) -> None:
    saved: list[dict[str, Any]] = []

    def h(req: httpx.Request) -> httpx.Response:
        if req.url.host == "identity.vismaonline.com":
            assert basic(req) == "cid:secret"
            assert parse_qs(req.content.decode())["refresh_token"] == ["old"]
            return httpx.Response(200, json={"access_token": "at", "refresh_token": "new", "expires_in": 3600})
        assert req.headers["authorization"] == "Bearer at"
        return httpx.Response(200, json={"Data": [{"Id": "g1", "Name": "Visma Kunde", "EmailAddress": "v@k.no"}], "Meta": {}})

    c = ctx(settings, h, {"client_id": "cid", "client_secret": "secret", "refresh_token": "old"}, save_credentials=saved.append)
    assert visma.list_customers(c, visma.ListInput())[0]["name"] == "Visma Kunde"
    assert saved == [{"refresh_token": "new"}] and c.credentials["refresh_token"] == "new"


def test_visma_expired_refresh_token_is_explained(settings: Settings) -> None:
    c = ctx(
        settings,
        lambda r: httpx.Response(400, json={"error": "invalid_grant"}),
        {"client_id": "a", "client_secret": "b", "refresh_token": "c"},
    )
    with pytest.raises(ToolError, match="consent step again"):
        visma.list_invoices(c, visma.ListInput())


# ----------------------------------------------------------------------- Unimicro
def _rsa_pem() -> tuple[str, Any]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return pem, key.public_key()


def test_unimicro_client_assertion_is_a_valid_rs256_jwt(settings: Settings) -> None:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    pem, pub = _rsa_pem()
    jwt = unimicro.client_assertion("client-1", pem, "https://login.unimicro.no/connect/token")
    head, body, sig = jwt.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
    pub.verify(base64.urlsafe_b64decode(pad(sig)), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    claims = json.loads(base64.urlsafe_b64decode(pad(body)))
    assert (
        claims["iss"] == claims["sub"] == "client-1" and claims["aud"].endswith("/connect/token") and claims["exp"] - claims["iat"] == 300
    )


def test_unimicro_token_flow_and_company_key(settings: Settings) -> None:
    pem, _ = _rsa_pem()

    def h(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/endpoints":
            return httpx.Response(200, json={"Identity": "https://test-login.unimicro.no/"})
        if req.url.host == "test-login.unimicro.no":
            form = parse_qs(req.content.decode())
            assert form["scope"] == ["AppFramework"] and form["grant_type"] == ["client_credentials"]
            return httpx.Response(200, json={"access_token": "ut", "expires_in": 3600})
        assert req.headers["companykey"] == "015eb513-753a-4942-9f6a-8ba930e33dc6"
        return httpx.Response(200, json=[{"ID": 3, "CustomerNumber": 100003, "Info": {"Name": "DNB-kunde"}, "OrgNumber": "911111111"}])

    c = ctx(
        settings, h, {"client_id": "c", "private_key": pem}, {"environment": "test", "company_key": "015eb513-753a-4942-9f6a-8ba930e33dc6"}
    )
    assert unimicro.feed_customers(c)[0]["Name"] == "DNB-kunde"


def test_unimicro_refuses_unknown_identity_server(settings: Settings) -> None:
    pem, _ = _rsa_pem()
    h = lambda r: httpx.Response(200, json={"Identity": "https://evil.example.com/"})  # noqa: E731
    c = ctx(settings, h, {"client_id": "c", "private_key": pem}, {"company_key": "015eb513-753a-4942-9f6a-8ba930e33dc6"})
    with pytest.raises(ToolError, match="unexpected identity server"):
        unimicro.list_invoices(c, unimicro.ListInput())


# ----------------------------------------------------------------------- HubSpot
def test_hubspot_search_and_paged_feed(settings: Settings) -> None:
    def h(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer pat"
        if req.url.path.endswith("/search"):
            assert json.loads(req.content)["query"] == "kari"
            return httpx.Response(200, json={"results": [{"id": "1", "properties": {"email": "kari@x.no"}}]})
        page2 = req.url.params.get("after") == "p2"
        res = [{"id": "3" if page2 else "2", "properties": {"firstname": "Ola", "lastname": "N"}}]
        return httpx.Response(200, json={"results": res, **({} if page2 else {"paging": {"next": {"after": "p2"}}})})

    c = ctx(settings, h, {"access_token": "pat"})
    assert hubspot.search_contacts(c, hubspot.SearchInput(query="kari"))[0]["email"] == "kari@x.no"
    assert [r["Id"] for r in hubspot.feed_customers(c)] == ["HubSpot:2", "HubSpot:3"]


# ----------------------------------------------------------------------- Demo
def test_demo_ledger_is_stable_and_labelled(settings: Settings) -> None:
    a = DEMO_LEDGER.feeds["Invoices"](ToolContext(settings, {}, {}))
    b = DEMO_LEDGER.feeds["Invoices"](ToolContext(settings, {}, {}))
    assert a == b and len(a) == 120 and {r["Source"] for r in a} == {"Demo"}
    assert all(r["Paid"] == (r["Outstanding"] == 0) for r in a)
