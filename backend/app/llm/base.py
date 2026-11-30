"""Model abstraction. Messages use the Anthropic Messages format (text / tool_use / tool_result blocks)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResponse:
    content: list[dict[str, Any]]
    stop_reason: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""

    @property
    def tool_uses(self) -> list[dict[str, Any]]:
        return [b for b in self.content if b.get("type") == "tool_use"]

    @property
    def text(self) -> str:
        return "\n".join(b["text"] for b in self.content if b.get("type") == "text")


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)


class LLM(ABC):
    name: str
    is_demo: bool = False

    @abstractmethod
    def complete(
        self, *, model: str, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec], max_tokens: int
    ) -> LLMResponse: ...
