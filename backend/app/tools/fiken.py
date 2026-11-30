"""Fiken API v2 (https://api.fiken.no/api/v2).

Auth: a personal API token (Fiken → Innstillinger → API) as a Bearer token. The API is a
paid add-on in Fiken. Personal tokens are meant for your own company; apps that serve other
companies must register an OAuth app with Fiken. Fiken allows one request at a time.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import (
    CredentialField,
    Integration,
    Tool,
    ToolContext,
    ToolError,
    check_response,
    customer_row,
    invoice_row,
    pick,
)

API = "https://api.fiken.no/api/v2"
SLUG = r"^[a-z0-9-]{1,100}$"


def _slug(ctx: ToolContext) -> str:
    import re

    slug = str(ctx.config.get("company_slug", ""))
    if not re.match(SLUG, slug):
        raise ToolError("Set the Fiken company slug on the connection (the part after /foretak/ in Fiken's URL)")
    return slug


def _get(ctx: ToolContext, path: str, params: dict[str, Any] | None = None) -> Any:
    with ctx.client(API, {"Authorization": f"Bearer {ctx.credentials['api_token']}", "Accept": "application/json"}) as c:
        resp = c.get(path, params=params)
    return check_response(resp, "Fiken")


def _cents(v: Any) -> float | None:
    """Fiken amounts are in øre (cents)."""
    try:
        return None if v is None else round(int(v) / 100, 2)
    except (TypeError, ValueError):
        return None


class ContactsInput(BaseModel):
    name: str | None = Field(None, max_length=200, description="Filter by name")
    email: str | None = Field(None, max_length=200)
    customers_only: bool = True
    page_size: int = Field(50, ge=1, le=100)


def list_contacts(ctx: ToolContext, a: ContactsInput) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"page": 0, "pageSize": a.page_size}
    if a.name:
        params["name"] = a.name
    if a.email:
        params["email"] = a.email
    if a.customers_only:
        params["customer"] = "true"
    rows = _get(ctx, f"/companies/{_slug(ctx)}/contacts", params)
    return [
        {k: r.get(k) for k in ("contactId", "name", "email", "organizationNumber", "customerNumber", "customer", "supplier")} for r in rows
    ]


class InvoicesInput(BaseModel):
    issued_from: date = Field(default_factory=lambda: date.today() - timedelta(days=90))
    settled: bool | None = Field(None, description="true = paid only, false = unpaid only")
    page_size: int = Field(50, ge=1, le=100)


def _invoices(ctx: ToolContext, issued_from: date, settled: bool | None, page_size: int, page: int = 0) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"page": page, "pageSize": page_size, "issueDateGe": issued_from.isoformat()}
    if settled is not None:
        params["settled"] = str(settled).lower()
    return list(_get(ctx, f"/companies/{_slug(ctx)}/invoices", params))


def list_invoices(ctx: ToolContext, a: InvoicesInput) -> list[dict[str, Any]]:
    return [
        {
            "id": r.get("invoiceId"),
            "number": r.get("invoiceNumber"),
            "customer": pick(r, "customer.name"),
            "issued": r.get("issueDate"),
            "due": r.get("dueDate"),
            "gross": _cents(r.get("gross")),
            "currency": r.get("currency", "NOK"),
            "settled": r.get("settled"),
        }
        for r in _invoices(ctx, a.issued_from, a.settled, a.page_size)
    ]


class CreateContactInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(None, max_length=200)
    organization_number: str | None = Field(None, pattern=r"^\d{9}$")


def create_contact(ctx: ToolContext, a: CreateContactInput) -> dict[str, Any]:
    body: dict[str, Any] = {"name": a.name, "customer": True}
    if a.email:
        body["email"] = a.email
    if a.organization_number:
        body["organizationNumber"] = a.organization_number
    with ctx.client(API, {"Authorization": f"Bearer {ctx.credentials['api_token']}"}) as c:
        resp = c.post(f"/companies/{_slug(ctx)}/contacts", json=body)
    if resp.status_code != 201:
        check_response(resp, "Fiken")
        raise ToolError(f"Fiken returned {resp.status_code}")
    return {"created": True, "location": resp.headers.get("Location", "")[:300]}


def feed_customers(ctx: ToolContext) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for page in range(50):  # up to 5 000 contacts
        rows = _get(ctx, f"/companies/{_slug(ctx)}/contacts", {"page": page, "pageSize": 100, "customer": "true"})
        out += [customer_row("Fiken", r.get("contactId"), r.get("name"), r.get("email"), r.get("organizationNumber")) for r in rows]
        if len(rows) < 100:
            break
    return out


def feed_invoices(ctx: ToolContext) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    since = date.today() - timedelta(days=730)
    for page in range(50):
        rows = _invoices(ctx, since, None, 100, page)
        for r in rows:
            gross, settled = _cents(r.get("gross")), r.get("settled")
            out.append(
                invoice_row(
                    "Fiken",
                    r.get("invoiceId"),
                    r.get("invoiceNumber"),
                    pick(r, "customer.name"),
                    r.get("issueDate"),
                    r.get("dueDate"),
                    gross,
                    0 if settled else gross,
                    r.get("currency", "NOK"),
                    bool(settled) if settled is not None else None,
                )
            )
        if len(rows) < 100:
            break
    return out


def verify(ctx: ToolContext) -> str:
    companies = _get(ctx, "/companies")
    slug = str(ctx.config.get("company_slug", ""))
    match = next((c for c in companies if c.get("slug") == slug), None)
    if not match:
        names = ", ".join(str(c.get("slug")) for c in companies[:5])
        raise ToolError(f"Token works, but company slug '{slug}' was not found (yours: {names})")
    return str(match.get("name", slug))


FIKEN = Integration(
    id="fiken",
    name="Fiken",
    description="Contacts and invoices; create customers.",
    category="accounting",
    credential_fields=[
        CredentialField("api_token", "Personal API token", help="Fiken → Innstillinger → API. The API is a paid add-on in Fiken.")
    ],
    config_fields=[
        CredentialField(
            "company_slug",
            "Company slug",
            secret=False,
            placeholder="fiken-demo-as",
            help="From the URL in Fiken: fiken.no/foretak/<slug>/",
        )
    ],
    docs_url="https://api.fiken.no/api/v2/docs/",
    tools=[
        Tool("fiken_list_contacts", "List or search contacts (customers) in Fiken.", ContactsInput, list_contacts),
        Tool("fiken_list_invoices", "List invoices in Fiken. Amounts are in NOK.", InvoicesInput, list_invoices),
        Tool("fiken_create_contact", "Create a customer contact in Fiken.", CreateContactInput, create_contact, writes=True),
    ],
    verify=verify,
    feeds={"Customers": feed_customers, "Invoices": feed_invoices},
)
