"""Streaming tool-calling over any OpenAI-compatible endpoint (Gemini, Groq, OpenRouter and others)."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Protocol

from openai import AsyncOpenAI

from app.config import get_settings

Message = dict[str, Any]


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class Completion:
    """The finished assistant message, ready to append to the history."""

    message: Message
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class ChatModel(Protocol):
    def stream(self, messages: list[Message], tools: list[dict[str, Any]]) -> AsyncIterator[TextDelta | Completion]:
        """Yield text as it arrives, then exactly one Completion."""
        ...


class OpenAICompatibleModel:
    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client
        self._model = model

    async def stream(
        self, messages: list[Message], tools: list[dict[str, Any]]
    ) -> AsyncIterator[TextDelta | Completion]:
        request: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": 0.2,
        }
        if tools:
            request["tools"] = tools
        response = await self._client.chat.completions.create(**request)
        text: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        input_tokens = output_tokens = 0
        async for chunk in response:
            if chunk.usage:
                input_tokens, output_tokens = chunk.usage.prompt_tokens, chunk.usage.completion_tokens
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                text.append(delta.content)
                yield TextDelta(delta.content)
            for part in delta.tool_calls or []:
                # Some providers send whole calls without an index; treat each new id as a new call.
                index = part.index if part.index is not None else len(calls)
                if part.id and index in calls and calls[index]["id"] not in ("", part.id):
                    index = max(calls) + 1
                call = calls.setdefault(
                    index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                )
                call["id"] = part.id or call["id"]
                if part.function:
                    call["function"]["name"] += part.function.name or ""
                    call["function"]["arguments"] += part.function.arguments or ""
                # Gemini attaches a signature here that must be echoed back with the call.
                call.update(part.model_extra or {})
        for index, call in calls.items():
            call["id"] = call["id"] or f"call_{index}"
        message: Message = {"role": "assistant", "content": "".join(text) or None}
        if calls:
            message["tool_calls"] = list(calls.values())
        yield Completion(
            message=message,
            tool_calls=[
                ToolCall(id=c["id"], name=c["function"]["name"], arguments=c["function"]["arguments"])
                for c in calls.values()
            ],
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


@lru_cache
def get_model() -> ChatModel | None:
    """The configured model, or None when no key is set."""
    settings = get_settings()
    key = settings.llm_api_key.get_secret_value()
    if not key or not settings.llm_model:
        return None
    client = AsyncOpenAI(base_url=settings.llm_base_url, api_key=key, max_retries=4, timeout=60)
    return OpenAICompatibleModel(client, settings.llm_model)
