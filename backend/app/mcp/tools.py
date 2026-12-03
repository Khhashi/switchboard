"""Turn the tools of connected MCP servers into Switchboard tools.

A server's tool list is a snapshot taken when an admin adds or refreshes the server. Agents
only ever see that snapshot, which protects against "rug pulls": a server changing a tool's
description after you trusted it.

Tool descriptions come from outside Switchboard and are shown to the model as part of the
tool definition, so they are a prompt-injection route of their own ("tool poisoning"). They
are length-capped, and a tool whose description or schema looks like it is trying to instruct
the model is flagged and left out until the server changes it.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.config import Settings
from app.db import McpServer
from app.mcp.client import MCPClient, MCPError, result_to_output
from app.runtime.engine import INJECTION
from app.tools.base import Integration, Tool, ToolContext, ToolError

MAX_DESCRIPTION = 1000
MAX_SCHEMA_CHARS = 20_000
_NAME_OK = re.compile(r"[^a-zA-Z0-9_-]")


class McpArgs(BaseModel):
    """Arguments are checked by the MCP server against its own schema; we only pass them on."""

    model_config = ConfigDict(extra="allow")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:16].strip("_")
    return slug or "server"


def tool_name(slug: str, original: str) -> str:
    """Name the model sees: mcp_<server>__<tool>, at most 64 characters, [a-zA-Z0-9_-]."""
    safe = _NAME_OK.sub("_", original) or "tool"
    name = f"mcp_{slug}__{safe}"
    if len(name) > 64:
        digest = hashlib.sha256(original.encode()).hexdigest()[:6]
        name = f"{name[:57]}_{digest}"
    return name


def _schema(raw: Any) -> dict[str, Any]:
    schema = raw if isinstance(raw, dict) else {}
    schema = {**schema, "type": "object"}
    schema.setdefault("properties", {})
    if len(json.dumps(schema)) > MAX_SCHEMA_CHARS:
        raise ValueError("schema too large")
    return schema


def snapshot(slug: str, raw_tools: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Clean a tools/list answer into what we store."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for t in raw_tools:
        original = str(t.get("name") or "")[:200]
        if not original:
            continue
        name = tool_name(slug, original)
        if name in seen:
            continue
        seen.add(name)
        description = str(t.get("description") or t.get("title") or "")[:MAX_DESCRIPTION]
        raw_ann = t.get("annotations")
        annotations: dict[str, Any] = raw_ann if isinstance(raw_ann, dict) else {}
        flags: list[str] = []
        try:
            schema = _schema(t.get("inputSchema"))
        except ValueError:
            schema, flags = {"type": "object", "properties": {}}, ["Argument schema is too large"]
        text = description + json.dumps(schema)
        if hits := sorted({m.group(0)[:60] for m in INJECTION.finditer(text)}):
            flags.append("Description looks like instructions to the AI: " + "; ".join(hits[:3]))
        out.append(
            {
                "name": name,
                "original": original,
                "description": description,
                "input_schema": schema,
                # Only tools the server explicitly marks read-only run without approval.
                "writes": annotations.get("readOnlyHint") is not True,
                "flagged": flags,
            }
        )
        if len(out) >= limit:
            break
    return out


def discover(settings: Settings, url: str, authorization: str, transport: Any = None) -> tuple[str, list[dict[str, Any]], str]:
    """Connect, list tools. Returns (server name, raw tools, normalised url). Raises MCPError."""
    client = MCPClient(settings, url, authorization, transport)
    with client:
        tools = client.list_tools(limit=settings.mcp_max_tools_per_server * 2)
    return client.server_name, tools, client.url


def _runner(original: str):  # type: ignore[no-untyped-def]
    def run(ctx: ToolContext, args: McpArgs) -> Any:
        arguments = args.model_dump()
        if len(json.dumps(arguments, default=str)) > 50_000:
            raise ToolError("Arguments are too large")
        try:
            with MCPClient(ctx.settings, ctx.config["url"], ctx.credentials.get("authorization", ""), ctx.transport) as client:
                result = client.call_tool(original, arguments)
        except MCPError as exc:
            raise ToolError(str(exc)) from exc
        is_error, value = result_to_output(result)
        if is_error:
            raise ToolError(f"The MCP tool reported an error: {value.get('text', '')[:1000]}")
        return value

    return run


def integration_for(server: McpServer) -> Integration:
    tools = [
        Tool(
            name=t["name"],
            description=(t["description"] or t["original"]) + f" (from the MCP server “{server.name}”)",
            input_model=McpArgs,
            run=_runner(t["original"]),
            writes=bool(t.get("writes", True)),
            raw_schema=t["input_schema"],
        )
        for t in server.tools or []
        if not t.get("flagged")
    ]
    return Integration(
        id=f"mcp:{server.id}",
        name=server.name,
        description=f"MCP server at {server.url.split('?')[0]}",
        tools=tools,
        category="mcp",
    )
