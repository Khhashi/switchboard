from __future__ import annotations

from typing import Any

import anthropic

from app.config import Settings
from app.llm.base import LLM, LLMError, LLMResponse, ToolSpec


class AnthropicLLM(LLM):
    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        if not settings.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY is not configured")
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value(), timeout=settings.llm_timeout_seconds, max_retries=2
        )

    def complete(self, *, model: str, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec], max_tokens: int) -> LLMResponse:
        try:
            msg = self._client.messages.create(
                model=model,
                system=system,
                max_tokens=max_tokens,
                messages=messages,  # type: ignore[arg-type]
                tools=[{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools],
            )
        except anthropic.APIError as exc:
            raise LLMError(f"Claude API error: {type(exc).__name__}") from exc
        content: list[dict[str, Any]] = []
        for b in msg.content:
            if isinstance(b, anthropic.types.TextBlock):
                content.append({"type": "text", "text": b.text})
            elif isinstance(b, anthropic.types.ToolUseBlock):
                content.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return LLMResponse(
            content=content,
            stop_reason=str(msg.stop_reason),
            input_tokens=msg.usage.input_tokens,
            output_tokens=msg.usage.output_tokens,
            model=msg.model,
        )
