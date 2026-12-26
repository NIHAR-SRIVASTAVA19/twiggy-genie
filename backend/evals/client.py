"""Black-box access to a running Twiggy, local or deployed, exactly as a browser would use it."""

import json
import time
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Self

import httpx


@dataclass
class Reply:
    text: str = ""
    tools: list[dict[str, Any]] = field(default_factory=list)
    preview: dict[str, Any] | None = None
    seconds: float = 0.0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


class GenieSession:
    """One fresh user and one conversation."""

    def __init__(self, base_url: str, profile: dict[str, Any]) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, timeout=180)
        self._profile = profile
        self._conversation: str | None = None

    async def __aenter__(self) -> Self:
        response = await self._http.post("/api/eval/token", json=self._profile)
        response.raise_for_status()
        self._http.headers["Authorization"] = f"Bearer {response.json()['token']}"
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self._http.aclose()

    async def say(self, message: str) -> Reply:
        reply = Reply()
        started = time.perf_counter()
        body = {"message": message, "conversation_id": self._conversation}
        async with self._http.stream("POST", "/api/chat", json=body) as response:
            if response.is_error:
                await response.aread()
                raise RuntimeError(f"Chat failed with {response.status_code}: {response.text}")
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    self._apply(reply, json.loads(line[6:]))
        reply.seconds = time.perf_counter() - started
        return reply

    def _apply(self, reply: Reply, event: dict[str, Any]) -> None:
        match event["type"]:
            case "start":
                self._conversation = event["conversation_id"]
            case "token":
                reply.text += event["text"]
            case "tool" if event["status"] != "running":
                reply.tools.append({k: event[k] for k in ("name", "arguments", "status", "summary")})
            case "preview":
                reply.preview = event["preview"]
            case "usage":
                reply.model_calls = event["model_calls"]
                reply.input_tokens, reply.output_tokens = event["input_tokens"], event["output_tokens"]
            case "error":
                reply.error = event["message"]

    async def orders(self) -> list[dict[str, Any]]:
        return list((await self._http.get("/api/orders")).raise_for_status().json())

    async def cart(self) -> dict[str, Any]:
        return dict((await self._http.get("/api/cart")).raise_for_status().json())
