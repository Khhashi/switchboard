from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import db as dbmod
from app.config import Settings
from app.db import Agent, Base, Organization
from app.llm.base import LLM, LLMResponse, ToolSpec
from app.tools.base import ToolContext


@pytest.fixture
def settings(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.chdir(tmp_path)
    return Settings(database_url="sqlite://", anthropic_api_key=None, app_secret_key="test-secret-key-123")  # type: ignore[arg-type]


@pytest.fixture
def db(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    monkeypatch.setattr(dbmod, "get_settings", lambda: settings)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as s:
        yield s


class ScriptedLLM(LLM):
    """Returns pre-defined responses in order and records what it was sent."""

    name = "scripted"

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, model: str, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec], max_tokens: int) -> LLMResponse:
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages)), "tools": [t.name for t in tools]})
        if not self.responses:
            return LLMResponse([{"type": "text", "text": "done"}], "end_turn")
        return self.responses.pop(0)


def tool_call(name: str, args: dict[str, Any], id_: str = "t1", text: str = "") -> LLMResponse:
    content: list[dict[str, Any]] = [{"type": "text", "text": text}] if text else []
    content.append({"type": "tool_use", "id": id_, "name": name, "input": args})
    return LLMResponse(content, "tool_use", input_tokens=10, output_tokens=5)


def final(text: str = "All done.") -> LLMResponse:
    return LLMResponse([{"type": "text", "text": text}], "end_turn", input_tokens=10, output_tokens=5)


class FakeAPI:
    """httpx MockTransport recording requests; route handler decides the response."""

    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler
        self.transport = httpx.MockTransport(self._record)

    def _record(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        return self._handler(req)


def make_agent(db: Session, tools: list[str], auto_approve: list[str] | None = None, max_steps: int = 8) -> Agent:
    org = db.query(Organization).first() or Organization(name="Test org")
    db.add(org)
    db.flush()
    a = Agent(
        org_id=org.id,
        name="t",
        instructions="test",
        model="claude-sonnet-5-5",
        tools=tools,
        auto_approve=auto_approve or [],
        max_steps=max_steps,
    )
    db.add(a)
    db.commit()
    return a


def contexts(
    settings: Settings,
    transport: httpx.BaseTransport | None,
    creds: dict[str, dict[str, Any]] | None = None,
    config: dict[str, dict[str, Any]] | None = None,
) -> Callable[[str], ToolContext | None]:
    creds = creds or {}
    config = config or {}

    def load(integration_id: str) -> ToolContext | None:
        if integration_id in ("builtin", "weather"):
            return ToolContext(settings, {}, {}, transport)
        if integration_id not in creds:
            return None
        return ToolContext(settings, creds[integration_id], config.get(integration_id, {}), transport)

    return load
