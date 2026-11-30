"""HubSpot CRM (https://api.hubapi.com), private app access token as Bearer.

Scopes needed on the private app: crm.objects.contacts.read, crm.objects.contacts.write
(only for creating), crm.objects.deals.read.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import CredentialField, Integration, Tool, ToolContext, check_response, customer_row

API = "https://api.hubapi.com"
CONTACT_PROPS = ["firstname", "lastname", "email", "company", "phone", "lifecyclestage"]
DEAL_PROPS = ["dealname", "amount", "dealstage", "closedate", "pipeline"]


def _client(ctx: ToolContext):  # type: ignore[no-untyped-def]
    return ctx.client(API, {"Authorization": f"Bearer {ctx.credentials['access_token']}", "Accept": "application/json"})


def _contact(r: dict[str, Any]) -> dict[str, Any]:
    p = r.get("properties") or {}
    return {"id": r.get("id"), **{k: p.get(k) for k in CONTACT_PROPS}}


class SearchInput(BaseModel):
    query: str = Field("", max_length=200, description="Free text: name, e-mail, company. Empty lists recent contacts")
    limit: int = Field(20, ge=1, le=100)


def search_contacts(ctx: ToolContext, a: SearchInput) -> list[dict[str, Any]]:
    with _client(ctx) as c:
        if a.query:
            resp = c.post("/crm/v3/objects/contacts/search", json={"query": a.query, "limit": a.limit, "properties": CONTACT_PROPS})
        else:
            resp = c.get("/crm/v3/objects/contacts", params={"limit": a.limit, "properties": ",".join(CONTACT_PROPS)})
    return [_contact(r) for r in check_response(resp, "HubSpot").get("results", [])]


class DealsInput(BaseModel):
    limit: int = Field(50, ge=1, le=100)


def list_deals(ctx: ToolContext, a: DealsInput) -> list[dict[str, Any]]:
    with _client(ctx) as c:
        resp = c.get("/crm/v3/objects/deals", params={"limit": a.limit, "properties": ",".join(DEAL_PROPS)})
    return [
        {"id": r.get("id"), **{k: (r.get("properties") or {}).get(k) for k in DEAL_PROPS}}
        for r in check_response(resp, "HubSpot").get("results", [])
    ]


class CreateContactInput(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    firstname: str | None = Field(None, max_length=100)
    lastname: str | None = Field(None, max_length=100)
    company: str | None = Field(None, max_length=200)


def create_contact(ctx: ToolContext, a: CreateContactInput) -> dict[str, Any]:
    props = {k: v for k, v in a.model_dump().items() if v}
    with _client(ctx) as c:
        resp = c.post("/crm/v3/objects/contacts", json={"properties": props})
    return _contact(check_response(resp, "HubSpot"))


def _pages(ctx: ToolContext, path: str, props: list[str], max_rows: int = 10_000) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    after: str | None = None
    with _client(ctx) as c:
        while len(out) < max_rows:
            params: dict[str, Any] = {"limit": 100, "properties": ",".join(props)}
            if after:
                params["after"] = after
            data = check_response(c.get(path, params=params), "HubSpot")
            out += data.get("results", [])
            after = ((data.get("paging") or {}).get("next") or {}).get("after")
            if not after:
                break
    return out


def feed_customers(ctx: ToolContext) -> list[dict[str, Any]]:
    rows = []
    for r in _pages(ctx, "/crm/v3/objects/contacts", CONTACT_PROPS):
        p = r.get("properties") or {}
        name = " ".join(filter(None, [p.get("firstname"), p.get("lastname")])) or p.get("company") or p.get("email")
        rows.append(customer_row("HubSpot", r.get("id"), name, p.get("email")))
    return rows


def feed_deals(ctx: ToolContext) -> list[dict[str, Any]]:
    from app.tools.base import as_date, as_money

    return [
        {
            "Id": f"HubSpot:{r.get('id')}",
            "Source": "HubSpot",
            "ExternalId": str(r.get("id")),
            "Name": (r.get("properties") or {}).get("dealname"),
            "Amount": as_money((r.get("properties") or {}).get("amount")),
            "Stage": (r.get("properties") or {}).get("dealstage"),
            "CloseDate": as_date((r.get("properties") or {}).get("closedate")),
        }
        for r in _pages(ctx, "/crm/v3/objects/deals", DEAL_PROPS)
    ]


def verify(ctx: ToolContext) -> str:
    with _client(ctx) as c:
        data = check_response(c.get("/account-info/v3/details"), "HubSpot")
    return f"HubSpot portal {data.get('portalId', '')}".strip()


HUBSPOT = Integration(
    id="hubspot",
    name="HubSpot CRM",
    description="Search contacts, list deals and create contacts.",
    category="crm",
    credential_fields=[
        CredentialField(
            "access_token",
            "Private app access token",
            placeholder="pat-eu1-…",
            help="HubSpot → Settings → Integrations → Private apps. Scopes: crm.objects.contacts.read/write, crm.objects.deals.read.",
        )
    ],
    docs_url="https://developers.hubspot.com/docs/api/crm/contacts",
    tools=[
        Tool("hubspot_search_contacts", "Search HubSpot contacts by name, e-mail or company.", SearchInput, search_contacts),
        Tool("hubspot_list_deals", "List deals in HubSpot.", DealsInput, list_deals),
        Tool("hubspot_create_contact", "Create a contact in HubSpot.", CreateContactInput, create_contact, writes=True),
    ],
    verify=verify,
    feeds={"Customers": feed_customers, "Deals": feed_deals},
)
