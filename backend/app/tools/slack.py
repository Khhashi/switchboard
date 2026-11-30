"""Slack Web API integration (fixed host slack.com)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import CredentialField, Integration, Tool, ToolContext, ToolError, check_response

API = "https://slack.com/api"
CHANNEL = r"^[A-Z0-9]{8,12}$"


def _call(ctx: ToolContext, method: str, *, params: dict[str, Any] | None = None, json: dict[str, Any] | None = None) -> dict[str, Any]:
    with ctx.client(API, {"Authorization": f"Bearer {ctx.credentials['bot_token']}"}) as c:
        resp = c.post(f"/{method}", json=json) if json is not None else c.get(f"/{method}", params=params)
    data = check_response(resp, "Slack")
    if not data.get("ok"):
        raise ToolError(f"Slack error: {str(data.get('error', 'unknown'))[:100]}")
    return dict(data)


class ListChannelsInput(BaseModel):
    limit: int = Field(50, ge=1, le=200)


def list_channels(ctx: ToolContext, a: ListChannelsInput) -> list[dict[str, Any]]:
    data = _call(ctx, "conversations.list", params={"limit": a.limit, "exclude_archived": "true", "types": "public_channel"})
    return [
        {
            "id": ch["id"],
            "name": ch["name"],
            "is_member": ch.get("is_member", False),
            "topic": (ch.get("topic") or {}).get("value", "")[:200],
        }
        for ch in data.get("channels", [])
    ]


class HistoryInput(BaseModel):
    channel_id: str = Field(pattern=CHANNEL, description="Channel ID such as C0123456789 (from slack_list_channels)")
    limit: int = Field(20, ge=1, le=100)


def channel_history(ctx: ToolContext, a: HistoryInput) -> list[dict[str, Any]]:
    data = _call(ctx, "conversations.history", params={"channel": a.channel_id, "limit": a.limit})
    return [{"user": m.get("user"), "text": str(m.get("text", ""))[:2000], "ts": m.get("ts")} for m in data.get("messages", [])]


class PostInput(BaseModel):
    channel_id: str = Field(pattern=CHANNEL, description="Channel ID such as C0123456789")
    text: str = Field(min_length=1, max_length=4000)


def post_message(ctx: ToolContext, a: PostInput) -> dict[str, Any]:
    allowed = [c.strip() for c in str(ctx.config.get("allowed_channels", "")).split(",") if c.strip()]
    if allowed and a.channel_id not in allowed:
        raise ToolError("This connection is not allowed to post to that channel")
    data = _call(ctx, "chat.postMessage", json={"channel": a.channel_id, "text": a.text, "unfurl_links": False})
    return {"channel": data.get("channel"), "ts": data.get("ts")}


def verify(ctx: ToolContext) -> str:
    data = _call(ctx, "auth.test", json={})
    return f"{data.get('team')} / @{data.get('user')}"


SLACK = Integration(
    id="slack",
    name="Slack",
    description="List channels, read recent messages and post messages.",
    credential_fields=[
        CredentialField(
            "bot_token",
            "Bot token",
            placeholder="xoxb-…",
            help="Scopes: channels:read, channels:history, chat:write. Invite the bot to channels it should use.",
        )
    ],
    config_fields=[
        CredentialField(
            "allowed_channels",
            "Allowed channels for posting (optional)",
            secret=False,
            placeholder="C0123456789, C0987654321",
            help="Comma-separated channel IDs. Empty = any channel the bot is in.",
        )
    ],
    docs_url="https://api.slack.com/authentication/basics",
    tools=[
        Tool("slack_list_channels", "List public Slack channels.", ListChannelsInput, list_channels),
        Tool("slack_channel_history", "Read recent messages in a Slack channel.", HistoryInput, channel_history),
        Tool("slack_post_message", "Post a message to a Slack channel.", PostInput, post_message, writes=True),
    ],
    verify=verify,
)
