"""Tool and integration framework.

Each tool declares a Pydantic input model (its JSON schema is what the model sees and its
validation is what protects the API call), whether it writes/changes external state, and
an implementation that receives only the credentials of its own integration.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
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

    def schema(self) -> dict[str, Any]:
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
