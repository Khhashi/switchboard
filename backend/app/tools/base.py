"""Tool and integration framework.

Each tool declares a Pydantic input model (its JSON schema is what the model sees and its
validation is what protects the API call), whether it writes/changes external state, and
an implementation that receives only the credentials of its own integration.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pydantic import BaseModel

from app.config import Settings


class ToolError(Exception):
    """An expected failure that is reported back to the model as a tool error."""


@dataclass
class ToolContext:
    settings: Settings
    credentials: dict[str, Any]
    config: dict[str, Any]
    transport: httpx.BaseTransport | None = None  # injectable for tests
    # Persists rotated credentials (e.g. a new OAuth refresh token). Set by the loader.
    save_credentials: Callable[[dict[str, Any]], None] | None = None

    def credential_key(self, *keys: str) -> str:
        """A stable, non-reversible cache key for these credentials (never the secret itself)."""
        raw = json.dumps([self.credentials.get(k, "") for k in keys] + [self.config.get("environment", "")])
        return hashlib.sha256(raw.encode()).hexdigest()

    def client(self, base_url: str, headers: dict[str, str] | None = None) -> httpx.Client:
        return httpx.Client(
            base_url=base_url,
            headers={"User-Agent": "Switchboard-Agent/0.1", **(headers or {})},
            timeout=self.settings.http_timeout_seconds,
            follow_redirects=False,
            transport=self.transport,
        )


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable[[ToolContext, Any], Any]
    writes: bool = False  # changes external state → requires human approval by default
    raw_schema: dict[str, Any] | None = None  # tools from MCP servers bring their own JSON Schema

    def schema(self) -> dict[str, Any]:
        if self.raw_schema is not None:
            return json.loads(json.dumps(self.raw_schema))  # a copy
        s = self.input_model.model_json_schema()
        s.pop("title", None)
        return s


@dataclass
class CredentialField:
    key: str
    label: str
    secret: bool = True
    placeholder: str = ""
    help: str = ""
    options: list[str] = field(default_factory=list)  # renders as a select; value must be one of these
    optional: bool = False


@dataclass
class Integration:
    id: str
    name: str
    description: str
    tools: list[Tool]
    credential_fields: list[CredentialField] = field(default_factory=list)
    config_fields: list[CredentialField] = field(default_factory=list)
    docs_url: str = ""
    verify: Callable[[ToolContext], str] | None = None  # returns a human-readable identity
    # Read-only data for the Power BI / Tableau feed: entity set name → rows in the shared schema.
    feeds: dict[str, Callable[[ToolContext], list[dict[str, Any]]]] = field(default_factory=dict)
    category: str = "general"  # general | accounting | crm | developer

    @property
    def requires_connection(self) -> bool:
        return bool(self.credential_fields or self.config_fields)


def check_response(resp: httpx.Response, service: str) -> Any:
    if resp.status_code in (401, 403):
        raise ToolError(f"{service} rejected the credentials or the token lacks the required scope ({resp.status_code})")
    if resp.status_code == 404:
        raise ToolError(f"{service}: resource not found")
    if resp.status_code == 429:
        raise ToolError(f"{service} rate limit reached; try again later")
    if 300 <= resp.status_code < 400:
        raise ToolError(f"{service} returned a redirect, which is not followed")
    if resp.status_code >= 400:
        raise ToolError(f"{service} error {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise ToolError(f"{service} returned a non-JSON response") from exc


class TokenCache:
    """Short-lived access tokens per credential set, kept in memory only."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self._lock:
            hit = self._data.get(key)
            if hit and hit[1] > time.monotonic():
                return hit[0]
            self._data.pop(key, None)
            return None

    def put(self, key: str, token: str, ttl_seconds: float) -> None:
        with self._lock:
            self._data[key] = (token, time.monotonic() + max(0.0, ttl_seconds - 60))  # renew a minute early

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


TOKENS = TokenCache()


# ------------------------------------------------------------------ shared schema for the BI feed
def pick(d: dict[str, Any] | None, *keys: str, default: Any = None) -> Any:
    """First present, non-empty value among keys; dotted keys walk nested objects."""
    for key in keys:
        cur: Any = d
        for part in key.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur not in (None, ""):
            return cur
    return default


def as_date(v: Any) -> str | None:
    if not v:
        return None
    s = str(v)[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        try:
            return datetime.fromisoformat(str(v)).date().isoformat()
        except ValueError:
            return None


def as_money(v: Any) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(Decimal(str(v)).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        return None


def customer_row(source: str, ext_id: Any, name: Any, email: Any = None, org: Any = None) -> dict[str, Any]:
    return {
        "Id": f"{source}:{ext_id}",
        "Source": source,
        "ExternalId": str(ext_id),
        "Name": str(name or "")[:300],
        "Email": (str(email)[:300] if email else None),
        "OrganizationNumber": (str(org)[:30] if org else None),
    }


def invoice_row(
    source: str,
    ext_id: Any,
    number: Any,
    customer: Any,
    issue: Any,
    due: Any,
    amount: Any,
    outstanding: Any = None,
    currency: Any = "NOK",
    paid: bool | None = None,
) -> dict[str, Any]:
    amt, out = as_money(amount), as_money(outstanding)
    if paid is None and out is not None:
        paid = out == 0
    return {
        "Id": f"{source}:{ext_id}",
        "Source": source,
        "ExternalId": str(ext_id),
        "InvoiceNumber": (str(number) if number not in (None, "") else None),
        "CustomerName": (str(customer)[:300] if customer else None),
        "IssueDate": as_date(issue),
        "DueDate": as_date(due),
        "Amount": amt,
        "Outstanding": out,
        "Currency": str(currency or "NOK")[:3].upper(),
        "Paid": paid,
    }
