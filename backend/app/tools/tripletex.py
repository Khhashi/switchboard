"""Tripletex API v2.

Auth: a consumer token + an employee token are exchanged for a session token
(PUT /token/session/:create). Every call then uses HTTP Basic with username "0"
(the token owner's own company) and the session token as the password.
Hosts are fixed: tripletex.no (production) or api-test.tripletex.tech (test).
"""

from __future__ import annotations

import base64
from datetime import date, timedelta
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

HOSTS = {"production": "https://tripletex.no/v2", "test": "https://api-test.tripletex.tech/v2"}
CUSTOMER_FIELDS = "id,name,email,organizationNumber,customerNumber,isInactive"
INVOICE_FIELDS = "id,invoiceNumber,invoiceDate,invoiceDueDate,amount,amountOutstanding,currency(code),customer(name)"


def _base(ctx: ToolContext) -> str:
    return HOSTS.get(str(ctx.config.get("environment", "production")), HOSTS["production"])


def _session(ctx: ToolContext) -> str:
    key = "tripletex:" + ctx.credential_key("consumer_token", "employee_token")
    if tok := TOKENS.get(key):
        return tok
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    with ctx.client(_base(ctx)) as c:
        resp = c.put(
            "/token/session/:create",
            params={
                "consumerToken": ctx.credentials["consumer_token"],
                "employeeToken": ctx.credentials["employee_token"],
                "expirationDate": tomorrow,
            },
        )
    data = check_response(resp, "Tripletex")
    token = pick(data, "value.token")
    if not token:
        raise ToolError("Tripletex did not return a session token")
    TOKENS.put(key, str(token), 6 * 3600)
    return str(token)


def _get(ctx: ToolContext, path: str, params: dict[str, Any]) -> dict[str, Any]:
    auth = base64.b64encode(f"0:{_session(ctx)}".encode()).decode()
    with ctx.client(_base(ctx), {"Authorization": f"Basic {auth}", "Accept": "application/json"}) as c:
        resp = c.get(path, params=params)
    return dict(check_response(resp, "Tripletex"))


def _post(ctx: ToolContext, path: str, body: dict[str, Any]) -> dict[str, Any]:
    auth = base64.b64encode(f"0:{_session(ctx)}".encode()).decode()
    with ctx.client(_base(ctx), {"Authorization": f"Basic {auth}", "Accept": "application/json"}) as c:
        resp = c.post(path, json=body)
    return dict(check_response(resp, "Tripletex"))


# ---------------------------------------------------------------- tools
class CustomersInput(BaseModel):
    email: str | None = Field(None, max_length=200, description="Exact e-mail to look up")
    organization_number: str | None = Field(None, pattern=r"^\d{9}$", description="Norwegian org. number (9 digits)")
    count: int = Field(50, ge=1, le=500)


def list_customers(ctx: ToolContext, a: CustomersInput) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"count": a.count, "fields": CUSTOMER_FIELDS}
    if a.email:
        params["email"] = a.email
    if a.organization_number:
        params["organizationNumber"] = a.organization_number
    return [
        {k: v.get(k) for k in ("id", "customerNumber", "name", "email", "organizationNumber", "isInactive")}
        for v in _get(ctx, "/customer", params).get("values", [])
    ]


class InvoicesInput(BaseModel):
    date_from: date = Field(default_factory=lambda: date.today() - timedelta(days=90), description="Invoice date from (inclusive)")
    date_to: date = Field(default_factory=lambda: date.today() + timedelta(days=1), description="Invoice date to (exclusive)")
    customer_id: int | None = Field(None, ge=1)
    count: int = Field(100, ge=1, le=1000)


def _invoices(ctx: ToolContext, a: InvoicesInput) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "invoiceDateFrom": a.date_from.isoformat(),
        "invoiceDateTo": a.date_to.isoformat(),
        "count": a.count,
        "fields": INVOICE_FIELDS,
    }
    if a.customer_id:
        params["customerId"] = a.customer_id
    return list(_get(ctx, "/invoice", params).get("values", []))


def list_invoices(ctx: ToolContext, a: InvoicesInput) -> list[dict[str, Any]]:
    return [
        {
            "id": v.get("id"),
            "number": v.get("invoiceNumber"),
            "customer": pick(v, "customer.name"),
            "date": v.get("invoiceDate"),
            "due": v.get("invoiceDueDate"),
            "amount": v.get("amount"),
            "outstanding": v.get("amountOutstanding"),
            "currency": pick(v, "currency.code", default="NOK"),
        }
        for v in _invoices(ctx, a)
    ]


class CreateCustomerInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(None, max_length=200)
    organization_number: str | None = Field(None, pattern=r"^\d{9}$")


def create_customer(ctx: ToolContext, a: CreateCustomerInput) -> dict[str, Any]:
    body: dict[str, Any] = {"name": a.name, "isCustomer": True}
    if a.email:
        body["email"] = a.email
    if a.organization_number:
        body["organizationNumber"] = a.organization_number
    v = _post(ctx, "/customer", body).get("value", {})
    return {"id": v.get("id"), "name": v.get("name"), "customerNumber": v.get("customerNumber")}


# ---------------------------------------------------------------- feed + verify
def feed_customers(ctx: ToolContext) -> list[dict[str, Any]]:
    rows = _get(ctx, "/customer", {"count": 10000, "fields": CUSTOMER_FIELDS}).get("values", [])
    return [customer_row("Tripletex", v.get("id"), v.get("name"), v.get("email"), v.get("organizationNumber")) for v in rows]


def feed_invoices(ctx: ToolContext) -> list[dict[str, Any]]:
    a = InvoicesInput(date_from=date.today() - timedelta(days=730), count=1000)
    return [
        invoice_row(
            "Tripletex",
            v.get("id"),
            v.get("invoiceNumber"),
            pick(v, "customer.name"),
            v.get("invoiceDate"),
            v.get("invoiceDueDate"),
            v.get("amount"),
            v.get("amountOutstanding"),
            pick(v, "currency.code", default="NOK"),
        )
        for v in _invoices(ctx, a)
    ]


def verify(ctx: ToolContext) -> str:
    data = _get(ctx, "/token/session/>whoAmI", {"fields": "company(name),employee(firstName,lastName)"})
    company = pick(data, "value.company.name", default="Tripletex")
    who = " ".join(filter(None, [pick(data, "value.employee.firstName"), pick(data, "value.employee.lastName")]))
    return f"{company} / {who}" if who else str(company)


TRIPLETEX = Integration(
    id="tripletex",
    name="Tripletex",
    description="Customers and outgoing invoices; create customers.",
    category="accounting",
    credential_fields=[
        CredentialField(
            "consumer_token", "Consumer token", help="From Tripletex when your API access is approved (test accounts get one by e-mail)."
        ),
        CredentialField("employee_token", "Employee token", help="Tripletex → your profile → API access → New token."),
    ],
    config_fields=[CredentialField("environment", "Environment", secret=False, options=["production", "test"])],
    docs_url="https://developer.tripletex.no/docs/documentation/authentication-and-tokens/",
    tools=[
        Tool("tripletex_list_customers", "List or look up customers in Tripletex.", CustomersInput, list_customers),
        Tool("tripletex_list_invoices", "List outgoing invoices in Tripletex for a date range.", InvoicesInput, list_invoices),
        Tool("tripletex_create_customer", "Create a customer in Tripletex.", CreateCustomerInput, create_customer, writes=True),
    ],
    verify=verify,
    feeds={"Customers": feed_customers, "Invoices": feed_invoices},
)
