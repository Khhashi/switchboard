"""Visma eAccounting API v2 (read-only).

Auth: OAuth 2.0 via https://identity.vismaonline.com/connect/token. You do the one-time
browser consent yourself (scopes ea:api offline_access ea:sales), then paste the client id,
client secret and the refresh token here. Switchboard exchanges the refresh token for 1-hour
access tokens and stores the new refresh token Visma returns each time (they rotate).
"""

from __future__ import annotations

import base64
from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import (
    TOKENS,
    CredentialField,
    Integration,
    Tool,
    ToolContext,
    ToolError,
    check_response,
    customer_row,
    invoice_row,
)

IDENTITY = "https://identity.vismaonline.com"
API = "https://eaccountingapi.vismaonline.com/v2"


def _token(ctx: ToolContext) -> str:
    key = "visma:" + ctx.credential_key("client_id", "refresh_token")
    if tok := TOKENS.get(key):
        return tok
    basic = base64.b64encode(f"{ctx.credentials['client_id']}:{ctx.credentials['client_secret']}".encode()).decode()
    with ctx.client(IDENTITY) as c:
        resp = c.post(
            "/connect/token",
            data={"grant_type": "refresh_token", "refresh_token": ctx.credentials["refresh_token"]},
            headers={"Authorization": f"Basic {basic}"},
        )
    if resp.status_code == 400:
        raise ToolError("Visma rejected the refresh token. Do the consent step again and paste the new refresh token")
    data = check_response(resp, "Visma")
    tok = data.get("access_token")
    if not tok:
        raise ToolError("Visma did not return an access token")
    new_refresh = data.get("refresh_token")
    if new_refresh and new_refresh != ctx.credentials["refresh_token"]:
        ctx.credentials["refresh_token"] = new_refresh  # rotate in memory …
        if ctx.save_credentials:
            ctx.save_credentials({"refresh_token": new_refresh})  # … and in the database
        key = "visma:" + ctx.credential_key("client_id", "refresh_token")
    TOKENS.put(key, str(tok), float(data.get("expires_in", 3600)))
    return str(tok)


def _get(ctx: ToolContext, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with ctx.client(API, {"Authorization": f"Bearer {_token(ctx)}", "Accept": "application/json"}) as c:
        resp = c.get(path, params=params)
    data = check_response(resp, "Visma")
    return [r for r in (data.get("Data") or []) if isinstance(r, dict)] if isinstance(data, dict) else []


def _all(ctx: ToolContext, path: str, limit: int = 10_000) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for page in range(1, 101):
        rows = _get(ctx, path, {"$page": page, "$pagesize": 100})
        out += rows
        if len(rows) < 100 or len(out) >= limit:
            break
    return out[:limit]


class ListInput(BaseModel):
    limit: int = Field(50, ge=1, le=100)


def list_customers(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    rows = _get(ctx, "/customers", {"$page": 1, "$pagesize": a.limit})
    return [
        {
            "id": r.get("Id"),
            "number": r.get("CustomerNumber"),
            "name": r.get("Name"),
            "email": r.get("EmailAddress"),
            "organizationNumber": r.get("CorporateIdentityNumber"),
        }
        for r in rows
    ]


def list_invoices(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    rows = _get(ctx, "/customerinvoices", {"$page": 1, "$pagesize": a.limit})
    return [
        {
            "id": r.get("Id"),
            "number": r.get("InvoiceNumber"),
            "customer": r.get("InvoiceCustomerName"),
            "date": r.get("InvoiceDate"),
            "due": r.get("DueDate"),
            "amount": r.get("TotalAmount"),
            "remaining": r.get("RemainingAmount"),
            "currency": r.get("CurrencyCode", "NOK"),
        }
        for r in rows
    ]


def feed_customers(ctx: ToolContext) -> list[dict[str, Any]]:
    return [
        customer_row("Visma", r.get("Id"), r.get("Name"), r.get("EmailAddress"), r.get("CorporateIdentityNumber"))
        for r in _all(ctx, "/customers")
    ]


def feed_invoices(ctx: ToolContext) -> list[dict[str, Any]]:
    return [
        invoice_row(
            "Visma",
            r.get("Id"),
            r.get("InvoiceNumber"),
            r.get("InvoiceCustomerName"),
            r.get("InvoiceDate"),
            r.get("DueDate"),
            r.get("TotalAmount"),
            r.get("RemainingAmount"),
            r.get("CurrencyCode", "NOK"),
        )
        for r in _all(ctx, "/customerinvoices")
    ]


def verify(ctx: ToolContext) -> str:
    with ctx.client(API, {"Authorization": f"Bearer {_token(ctx)}", "Accept": "application/json"}) as c:
        data = check_response(c.get("/companysettings"), "Visma")
    return str(data.get("Name") or "Visma eAccounting company")


VISMA = Integration(
    id="visma",
    name="Visma eAccounting",
    description="Read customers and customer invoices. Needs an API client from Visma.",
    category="accounting",
    credential_fields=[
        CredentialField("client_id", "Client ID", secret=False, help="From Visma's developer portal (Norway: api_eaccounting@visma.com)."),
        CredentialField("client_secret", "Client secret"),
        CredentialField(
            "refresh_token",
            "Refresh token",
            help="From the one-time consent (scopes: ea:api offline_access ea:sales). Switchboard keeps it up to date.",
        ),
    ],
    docs_url="https://developer.vismaonline.com/docs/authentication",
    tools=[
        Tool("visma_list_customers", "List customers in Visma eAccounting.", ListInput, list_customers),
        Tool("visma_list_invoices", "List customer invoices in Visma eAccounting.", ListInput, list_invoices),
    ],
    verify=verify,
    feeds={"Customers": feed_customers, "Invoices": feed_invoices},
)
