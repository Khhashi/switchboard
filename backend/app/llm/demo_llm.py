"""A deterministic, keyword-driven stand-in model used when no API key is configured.

It is NOT an AI model. It exists so the platform (tool calls, approvals, traces) can be
explored without credentials, and every reply it produces is prefixed with "[Demo model]".
"""

from __future__ import annotations

import ast
import json
import re
import uuid
from typing import Any

from app.llm.base import LLM, LLMResponse, ToolSpec

PREFIX = "[Demo model] "


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m["role"] == "user" and isinstance(m["content"], str):
            return m["content"]
    return ""


def _pick_mcp(text: str, tools: dict[str, ToolSpec]) -> tuple[str, dict[str, Any]] | None:
    """MCP tools: call the one whose name (or the part after "__") appears in the request,
    with the first {...} JSON object in the request as its arguments."""
    t = text.lower()
    for name in sorted((n for n in tools if n.startswith("mcp_")), key=len, reverse=True):
        short = name.split("__", 1)[-1].lower()
        if name.lower() in t or re.search(rf"\b{re.escape(short)}\b", t):
            args: dict[str, Any] = {}
            if m := re.search(r"\{.*\}", text, re.S):
                try:
                    parsed = json.loads(m.group(0))
                    args = parsed if isinstance(parsed, dict) else {}
                except ValueError:
                    args = {}
            return name, args
    return None


def _pick_tool(text: str, tools: dict[str, ToolSpec]) -> tuple[str, dict[str, Any]] | None:
    if hit := _pick_mcp(text, tools):
        return hit
    t = text.lower()
    repo = re.search(r"\b([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100})\b", text)
    channel = re.search(r"\b(C[A-Z0-9]{8,11})\b", text)
    if "slack_post_message" in tools and channel and re.search(r"\b(post|send|skriv|send|publiser)\b", t):
        quoted = re.search(r"[\"“']([^\"”']{1,500})[\"”']", text)
        return "slack_post_message", {"channel_id": channel.group(1), "text": quoted.group(1) if quoted else "Hello from Switchboard"}
    if "github_create_issue" in tools and repo and re.search(r"\b(create|open|opprett|lag)\b", t):
        quoted = re.search(r"[\"“']([^\"”']{1,200})[\"”']", text)
        return "github_create_issue", {"owner": repo.group(1), "repo": repo.group(2), "title": quoted.group(1) if quoted else "New issue"}
    if "github_list_issues" in tools and repo and re.search(r"issue|bug|sak", t):
        return "github_list_issues", {"owner": repo.group(1), "repo": repo.group(2), "limit": 5}
    unpaid = bool(re.search(r"unpaid|ubetalt|utestående|overdue|forfalt", t))
    for suffix, pattern in (
        ("_list_invoices", r"invoice|faktura"),
        ("_list_deals", r"deal|avtale|salgsmulighet"),
        ("_search_contacts", r"contact|kontakt"),
        ("_list_customers", r"customer|kunde"),
        ("_list_contacts", r"customer|kunde|kontakt"),
    ):
        name = next((n for n in tools if n.endswith(suffix)), None)
        if name and re.search(pattern, t):
            args: dict[str, Any] = {}
            if name == "demo_list_invoices":
                args = {"unpaid_only": unpaid, "limit": 20}
            elif name == "fiken_list_invoices" and unpaid:
                args = {"settled": False}
            return name, args
    if "slack_list_channels" in tools and re.search(r"channel|kanal", t):
        return "slack_list_channels", {"limit": 20}
    if "weather_forecast" in tools and re.search(r"weather|vær|forecast|temperatur", t):
        loc = re.search(r"\b(?:in|i|for)\s+([A-ZÆØÅ][\wæøåÆØÅ-]+)", text)
        return "weather_forecast", {"location": loc.group(1) if loc else "Oslo", "days": 3}
    if "calculator" in tools:
        for cand in reversed(re.findall(r"\(?-?\d[\d\s.()]*(?:[+\-*/^]\s*\(?-?\d[\d\s.()]*)+", text)):
            expr = cand.replace("^", "**").strip()
            try:
                ast.parse(expr, mode="eval")
                return "calculator", {"expression": expr}
            except SyntaxError:
                continue
    if "get_current_time" in tools and re.search(r"time|klokk|tid|date|dato|dag", t):
        tz = "Europe/Oslo" if re.search(r"oslo|norge|norway|norsk", t) else "UTC"
        return "get_current_time", {"timezone": tz}
    return None


class DemoLLM(LLM):
    name = "demo"
    is_demo = True

    def complete(self, *, model: str, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec], max_tokens: int) -> LLMResponse:
        last = messages[-1]
        if last["role"] == "user" and isinstance(last["content"], list):  # tool results came back
            parts = []
            for block in last["content"]:
                if block.get("type") == "tool_result":
                    raw = block.get("content")
                    text = raw if isinstance(raw, str) else json.dumps(raw)
                    inner = re.search(r"<tool_output[^>]*>\n?([\s\S]*?)\n?</tool_output>", text)
                    text = inner.group(1) if inner else text
                    status = "failed" if block.get("is_error") else "returned"
                    parts.append(f"The tool {status}:\n{text[:1500]}")
            return LLMResponse([{"type": "text", "text": PREFIX + "\n\n".join(parts)}], "end_turn", model="demo")
        pick = _pick_tool(_last_user_text(messages), {t.name: t for t in tools})
        if pick:
            name, args = pick
            return LLMResponse(
                [
                    {"type": "text", "text": PREFIX + f"Calling `{name}`."},
                    {"type": "tool_use", "id": f"toolu_demo_{uuid.uuid4().hex[:12]}", "name": name, "input": args},
                ],
                "tool_use",
                model="demo",
            )
        names = ", ".join(t.name for t in tools) or "none"
        return LLMResponse(
            [
                {
                    "type": "text",
                    "text": PREFIX + "I'm a scripted stand-in, not an AI model. Set ANTHROPIC_API_KEY for real "
                    f"answers. I can demonstrate these tools by keyword: {names}.",
                }
            ],
            "end_turn",
            model="demo",
        )
