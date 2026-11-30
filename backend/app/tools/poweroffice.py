"""PowerOffice Go API v2 (read-only).

Auth (client credentials): POST {host}/OAuth/Token with
  Authorization: Basic base64(application_key:client_key)
  Ocp-Apim-Subscription-Key: <subscription key>
  body grant_type=client_credentials
The access token lasts 20 minutes. Every API call sends the Bearer token plus the
subscription key. Keys come from PowerOffice's developer portal (partner access).
Field names differ between endpoints/versions, so mapping uses several candidates.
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
    pick,
)

HOSTS = {
    "production": ("https://goapi.poweroffice.net/OAuth/Token", "https://goapi.poweroffice.net/v2"),
    "demo": ("https://goapi.poweroffice.net/Demo/OAuth/Token", "https://goapi.poweroffice.net/Demo/v2"),
}


def _hosts(ctx: ToolContext) -> tuple[str, str]:
    return HOSTS.get(str(ctx.config.get("environment", "production")), HOSTS["production"])


def _token(ctx: ToolContext) -> str:
    key = "poweroffice:" + ctx.credential_key("application_key", "client_key", "subscription_key")
    if tok := TOKENS.get(key):
        return tok
    token_url, _ = _hosts(ctx)
    basic = base64.b64encode(f"{ctx.credentials['application_key']}:{ctx.credentials['client_key']}".encode()).decode()
    with ctx.client(token_url.rsplit("/OAuth/", 1)[0]) as c:
        resp = c.post(
            "/OAuth/Token",
            data={"grant_type": "client_credentials"},
            headers={"Authorization": f"Basic {basic}", "Ocp-Apim-Subscription-Key": ctx.credentials["subscription_key"]},
        )
    data = check_response(resp, "PowerOffice")
    tok = data.get("access_token")
    if not tok:
        raise ToolError("PowerOffice did not return an access token")
    TOKENS.put(key, str(tok), float(data.get("expires_in", 1200)))
    return str(tok)


def _get(ctx: ToolContext, path: str, params: dict[str, Any] | None = None) -> Any:
    _, base = _hosts(ctx)
    headers = {
        "Authorization": f"Bearer {_token(ctx)}",
        "Ocp-Apim-Subscription-Key": ctx.credentials["subscription_key"],
        "Accept": "application/json",
    }
    with ctx.client(base, headers) as c:
        resp = c.get(path, params=params)
    data = check_response(resp, "PowerOffice")
    return data.get("data", data) if isinstance(data, dict) else data


def _rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for k in ("data", "Data", "items", "value"):
            if isinstance(data.get(k), list):
                return [r for r in data[k] if isinstance(r, dict)]
    return []


class ListInput(BaseModel):
    limit: int = Field(50, ge=1, le=500)


def list_customers(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    return [
        {
            "id": pick(r, "Id", "id"),
            "number": pick(r, "Number", "CustomerNumber"),
            "name": pick(r, "Name", "LegalName"),
            "email": pick(r, "EmailAddress", "Email", "InvoiceEmailAddress"),
            "organizationNumber": pick(r, "OrganizationNumber", "VatNumber"),
        }
        for r in _rows(_get(ctx, "/Customers"))[: a.limit]
    ]


def _invoice_fields(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": pick(r, "Id", "id"),
        "number": pick(r, "InvoiceNo", "InvoiceNumber", "DocumentNo"),
        "customer": pick(r, "CustomerName", "Customer.Name"),
        "date": pick(r, "InvoiceDate", "OrderDate", "VoucherDate"),
        "due": pick(r, "DueDate", "PaymentDueDate"),
        "amount": pick(r, "TotalAmount", "NetAmount", "Amount"),
        "currency": pick(r, "CurrencyCode", "Currency", default="NOK"),
    }


def list_invoices(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    return [_invoice_fields(r) for r in _rows(_get(ctx, "/OutgoingInvoices"))[: a.limit]]


def feed_customers(ctx: ToolContext) -> list[dict[str, Any]]:
    return [
        customer_row(
            "PowerOffice",
            pick(r, "Id", "id"),
            pick(r, "Name", "LegalName"),
            pick(r, "EmailAddress", "Email"),
            pick(r, "OrganizationNumber", "VatNumber"),
        )
        for r in _rows(_get(ctx, "/Customers"))
    ]


def feed_invoices(ctx: ToolContext) -> list[dict[str, Any]]:
    out = []
    for r in _rows(_get(ctx, "/OutgoingInvoices")):
        f = _invoice_fields(r)
        out.append(
            invoice_row(
                "PowerOffice",
                f["id"],
                f["number"],
                f["customer"],
                f["date"],
                f["due"],
                f["amount"],
                pick(r, "RemainingAmount", "Balance"),
                f["currency"],
            )
        )
    return out


def verify(ctx: ToolContext) -> str:
    _token(ctx)
    return "PowerOffice Go client"


POWEROFFICE = Integration(
    id="poweroffice",
    name="PowerOffice Go",
    description="Read customers and outgoing invoices. Needs keys from PowerOffice's developer portal.",
    category="accounting",
    credential_fields=[
        CredentialField("application_key", "Application key", help="Your integration's key (from PowerOffice)."),
        CredentialField("client_key", "Client key", help="Created when the integration is added on a client in PowerOffice Go."),
        CredentialField("subscription_key", "Subscription key", help="From the PowerOffice developer portal (API v2)."),
    ],
    config_fields=[CredentialField("environment", "Environment", secret=False, options=["production", "demo"])],
    docs_url="https://developer.poweroffice.net/documentation/authentication",
    tools=[
        Tool("poweroffice_list_customers", "List customers in PowerOffice Go.", ListInput, list_customers),
        Tool("poweroffice_list_invoices", "List outgoing invoices in PowerOffice Go.", ListInput, list_invoices),
    ],
    verify=verify,
    feeds={"Customers": feed_customers, "Invoices": feed_invoices},
)
