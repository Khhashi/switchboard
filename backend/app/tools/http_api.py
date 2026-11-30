"""Custom HTTP API integration: call a user-configured REST API safely.

* Base URL is fixed per connection; the model can only choose a relative path.
* https only, public IPs only, DNS pinned to the validated address, no redirects.
* GET is a read tool; POST is a write tool (approval required by default).
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.core.ssrf import UnsafeURL, resolve_public, validate_base_url
from app.tools.base import CredentialField, Integration, Tool, ToolContext, ToolError

PATH = r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]{0,300}$"


class GetInput(BaseModel):
    path: str = Field(pattern=PATH, description="Path relative to the API base URL, e.g. /v1/orders")
    query: dict[str, str] = Field(default_factory=dict, description="Query parameters")


class PostInput(BaseModel):
    path: str = Field(pattern=PATH)
    body: dict[str, Any] = Field(default_factory=dict, description="JSON body")


def _request(ctx: ToolContext, method: str, path: str, *, params: dict[str, str] | None = None, body: Any = None) -> Any:
    if ".." in path or "//" in path:
        raise ToolError("Path traversal is not allowed")
    try:
        base = validate_base_url(str(ctx.config.get("base_url", "")))
    except UnsafeURL as exc:
        raise ToolError(f"Connection misconfigured: {exc}") from exc
    allowed = [p.strip() for p in str(ctx.config.get("allowed_paths", "")).split(",") if p.strip()]
    if allowed and not any(path.startswith(p) for p in allowed):
        raise ToolError("Path is not in this connection's allowed path prefixes")
    parts = urlsplit(base)
    host, port = parts.hostname or "", parts.port or 443
    headers = {"Accept": "application/json"}
    token = ctx.credentials.get("api_key")
    if token:
        header = str(ctx.config.get("auth_header") or "Authorization")
        if not re.match(r"^[A-Za-z0-9-]{1,64}$", header):
            raise ToolError("Invalid auth header name")
        headers[header] = f"Bearer {token}" if header.lower() == "authorization" else str(token)
    if ctx.transport is None:  # real network: pin to a validated public IP
        try:
            ip = resolve_public(host, port)
        except UnsafeURL as exc:
            raise ToolError(str(exc)) from exc
        url = f"https://{ip if ':' not in ip else f'[{ip}]'}:{port}{parts.path}{path}"
        extensions = {"sni_hostname": host}
        headers["Host"] = host if port == 443 else f"{host}:{port}"
    else:
        url, extensions = f"{base}{path}", {}
    with ctx.client("") as c:
        resp = c.request(method, url, params=params, json=body, headers=headers, extensions=extensions)
    if 300 <= resp.status_code < 400:
        raise ToolError("Redirects are not followed")
    if resp.status_code >= 400:
        raise ToolError(f"API returned {resp.status_code}: {resp.text[:300]}")
    text = resp.text[: ctx.settings.max_tool_output_chars]
    try:
        return json.loads(text)
    except ValueError:
        return {"status": resp.status_code, "text": text}


def http_get(ctx: ToolContext, a: GetInput) -> Any:
    return _request(ctx, "GET", a.path, params=a.query)


def http_post(ctx: ToolContext, a: PostInput) -> Any:
    return _request(ctx, "POST", a.path, body=a.body)


def verify(ctx: ToolContext) -> str:
    try:
        base = validate_base_url(str(ctx.config.get("base_url", "")))
    except UnsafeURL as exc:
        raise ToolError(str(exc)) from exc
    return base


HTTP_API = Integration(
    id="http_api",
    name="Custom HTTP API",
    description="Call your own REST API. The agent can only choose paths under the configured base URL.",
    credential_fields=[CredentialField("api_key", "API key (optional)", placeholder="sent as Bearer token")],
    config_fields=[
        CredentialField("base_url", "Base URL", secret=False, placeholder="https://api.example.com"),
        CredentialField("auth_header", "Auth header name", secret=False, placeholder="Authorization"),
        CredentialField("allowed_paths", "Allowed path prefixes (optional)", secret=False, placeholder="/v1/orders, /v1/customers"),
    ],
    tools=[
        Tool("http_get", "GET a JSON resource from the connected API.", GetInput, http_get),
        Tool("http_post", "POST a JSON body to the connected API.", PostInput, http_post, writes=True),
    ],
    verify=verify,
)
