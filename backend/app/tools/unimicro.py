"""Unimicro platform (also DNB Regnskap, Eika Regnskap, Azets Complete), read-only.

Auth: certificate-based client credentials ("server application"). We sign a short-lived
JWT (RS256) with your private key as the client assertion and POST it to the identity
server's /connect/token with scope AppFramework. The identity server is discovered from
{base}/api/endpoints and must be on a known Unimicro-family domain. Calls send the Bearer
token and the CompanyKey header that selects the company.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import uuid
from typing import Any
from urllib.parse import urlsplit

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

ENVIRONMENTS = {
    "unimicro": "https://app.unimicro.no",
    "unimicro-smb": "https://smb.unimicro.no",
    "dnb-regnskap": "https://dnbregnskap.dnb.no",
    "eika-regnskap": "https://system.eikaregnskap.no",
    "azets-complete": "https://complete.azets.no",
    "test": "https://test.unimicro.no",
}
IDENTITY_DOMAINS = ("unimicro.no", "unieconomy.no", "dnb.no", "eikaregnskap.no", "azets.no")
COMPANY_KEY = r"^[0-9a-fA-F-]{36}$"


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _base(ctx: ToolContext) -> str:
    return ENVIRONMENTS.get(str(ctx.config.get("environment", "unimicro")), ENVIRONMENTS["unimicro"])


def _token_endpoint(ctx: ToolContext) -> str:
    with ctx.client(_base(ctx)) as c:
        data = check_response(c.get("/api/endpoints"), "Unimicro")
    identity = str(data.get("Identity") or "")
    host = urlsplit(identity).hostname or ""
    if not identity.startswith("https://") or not any(host == d or host.endswith("." + d) for d in IDENTITY_DOMAINS):
        raise ToolError("Unimicro returned an unexpected identity server; refusing to send credentials there")
    return identity.rstrip("/") + "/connect/token"


def client_assertion(client_id: str, pem: str, audience: str) -> str:
    """RS256 JWT signed with the private key in `pem` (which may also contain the certificate)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except ValueError as exc:
        raise ToolError("The private key could not be read (PEM, unencrypted RSA key expected)") from exc
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ToolError("An RSA private key is required")
    header: dict[str, Any] = {"alg": "RS256", "typ": "JWT"}
    cert = re.search(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", pem, re.S)
    if cert:
        der = x509.load_pem_x509_certificate(cert.group(0).encode()).public_bytes(serialization.Encoding.DER)
        header["x5t"] = _b64url(hashlib.sha1(der).digest())  # noqa: S324 - thumbprint format required by JWT x5t
    now = int(time.time())
    claims = {"iss": client_id, "sub": client_id, "aud": audience, "jti": str(uuid.uuid4()), "iat": now, "nbf": now, "exp": now + 300}
    signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(claims).encode())}"
    sig = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(sig)}"


def _token(ctx: ToolContext) -> str:
    key = "unimicro:" + ctx.credential_key("client_id", "private_key")
    if tok := TOKENS.get(key):
        return tok
    endpoint = _token_endpoint(ctx)
    parts = urlsplit(endpoint)
    assertion = client_assertion(ctx.credentials["client_id"], ctx.credentials["private_key"], endpoint)
    with ctx.client(f"{parts.scheme}://{parts.netloc}") as c:
        resp = c.post(
            parts.path,
            data={
                "client_id": ctx.credentials["client_id"],
                "scope": "AppFramework",
                "grant_type": "client_credentials",
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": assertion,
            },
        )
    data = check_response(resp, "Unimicro")
    tok = data.get("access_token")
    if not tok:
        raise ToolError("Unimicro did not return an access token")
    TOKENS.put(key, str(tok), float(data.get("expires_in", 3600)))
    return str(tok)


def _get(ctx: ToolContext, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    company = str(ctx.config.get("company_key", ""))
    if not re.match(COMPANY_KEY, company):
        raise ToolError("Set the CompanyKey (a GUID) on the connection")
    with ctx.client(_base(ctx), {"Authorization": f"Bearer {_token(ctx)}", "CompanyKey": company, "Accept": "application/json"}) as c:
        data = check_response(c.get(path, params=params), "Unimicro")
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


class ListInput(BaseModel):
    limit: int = Field(50, ge=1, le=500)


def _customer(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": pick(r, "ID", "Id"),
        "number": pick(r, "CustomerNumber"),
        "name": pick(r, "Info.Name", "Name"),
        "email": pick(r, "Info.DefaultEmail.EmailAddress", "EmailAddress"),
        "organizationNumber": pick(r, "OrgNumber", "OrganizationNumber"),
    }


def _invoice(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": pick(r, "ID", "Id"),
        "number": pick(r, "InvoiceNumber"),
        "customer": pick(r, "CustomerName"),
        "date": pick(r, "InvoiceDate"),
        "due": pick(r, "PaymentDueDate", "DueDate"),
        "amount": pick(r, "TaxInclusiveAmount", "TaxInclusiveAmountCurrency"),
        "outstanding": pick(r, "RestAmount", "RestAmountCurrency"),
        "currency": pick(r, "CurrencyCode.Code", "CurrencyCode", default="NOK"),
    }


def list_customers(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    return [_customer(r) for r in _get(ctx, "/api/biz/customers", {"expand": "Info,Info.DefaultEmail", "top": a.limit})]


def list_invoices(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    return [_invoice(r) for r in _get(ctx, "/api/biz/invoices", {"top": a.limit, "orderby": "InvoiceDate desc"})]


def feed_customers(ctx: ToolContext) -> list[dict[str, Any]]:
    src = "Unimicro"
    return [
        customer_row(src, c["id"], c["name"], c["email"], c["organizationNumber"])
        for c in map(_customer, _get(ctx, "/api/biz/customers", {"expand": "Info,Info.DefaultEmail", "top": 10000}))
    ]


def feed_invoices(ctx: ToolContext) -> list[dict[str, Any]]:
    return [
        invoice_row("Unimicro", i["id"], i["number"], i["customer"], i["date"], i["due"], i["amount"], i["outstanding"], i["currency"])
        for i in map(_invoice, _get(ctx, "/api/biz/invoices", {"top": 10000}))
    ]


def verify(ctx: ToolContext) -> str:
    _token(ctx)
    return f"Unimicro ({ctx.config.get('environment', 'unimicro')})"


UNIMICRO = Integration(
    id="unimicro",
    name="Unimicro / DNB Regnskap",
    description="Read customers and invoices from Unimicro, DNB Regnskap, Eika Regnskap or Azets Complete.",
    category="accounting",
    credential_fields=[
        CredentialField("client_id", "Client ID", secret=False, help="From your server client in Unimicro's developer portal."),
        CredentialField(
            "private_key",
            "Private key (PEM)",
            placeholder="-----BEGIN PRIVATE KEY-----",
            help="The key of the certificate you uploaded to the server client. You may paste the certificate after it.",
        ),
    ],
    config_fields=[
        CredentialField("environment", "System", secret=False, options=list(ENVIRONMENTS)),
        CredentialField(
            "company_key",
            "CompanyKey",
            secret=False,
            placeholder="015eb513-753a-4942-9f6a-8ba930e33dc6",
            help="GUID of the company to read.",
        ),
    ],
    docs_url="https://developer.unimicro.no/guide/authentication/server",
    tools=[
        Tool("unimicro_list_customers", "List customers in Unimicro / DNB Regnskap.", ListInput, list_customers),
        Tool("unimicro_list_invoices", "List customer invoices in Unimicro / DNB Regnskap.", ListInput, list_invoices),
    ],
    verify=verify,
    feeds={"Customers": feed_customers, "Invoices": feed_invoices},
)
