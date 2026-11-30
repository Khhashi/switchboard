"""Example agents created for every new organisation."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import Settings
from app.db import Agent

EXAMPLES = [
    dict(
        name="Everyday assistant",
        description="Example agent: time, maths and weather. Works without any account.",
        instructions="Help the user with quick everyday questions. Prefer tools over guessing. Answer in the user's language.",
        tools=["get_current_time", "calculator", "weather_forecast"],
        max_steps=6,
    ),
    dict(
        name="Finance assistant",
        description="Example agent: answers questions about customers and invoices. Uses the demo ledger (sample data) until you connect your accounting system.",
        instructions="You help with accounting questions. Look up invoices and customers with tools; never guess numbers. "
        "Sum amounts with the calculator. Say which system the data came from. Answer in the user's language.",
        tools=["demo_list_invoices", "demo_list_customers", "calculator"],
        max_steps=8,
    ),
    dict(
        name="GitHub triage",
        description="Example agent: summarises open issues and drafts new ones (creating needs approval).",
        instructions="You triage GitHub issues. Group open issues by theme, flag likely duplicates and suggest labels. "
        "Only create issues when the user explicitly asks.",
        tools=["github_list_issues", "github_get_issue", "github_create_issue", "github_comment_on_issue"],
        max_steps=10,
    ),
    dict(
        name="Slack announcer",
        description="Example agent: drafts and posts updates to Slack (posting needs approval).",
        instructions="Write short, friendly Slack updates. Always show the final text before posting.",
        tools=["slack_list_channels", "slack_channel_history", "slack_post_message", "get_current_time"],
        max_steps=8,
    ),
]


def seed_examples(db: Session, org_id: str, settings: Settings) -> None:
    for e in EXAMPLES:
        db.add(Agent(org_id=org_id, model=settings.default_model, auto_approve=[], **e))
