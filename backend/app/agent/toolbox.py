"""Genie's connection to the Twiggy MCP server, using the user's own bearer token like any other client."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp_types import TextContent

# Withheld from the model. Only `runner` calls it, after the user's own yes.
PLACE_ORDER = "place_order"


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: dict[str, Any]
    text: str


class Toolbox:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def specs_for_model(self) -> list[dict[str, Any]]:
        listing = await self._client.list_tools()
        return [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
            }
            for t in listing.tools
            if t.name != PLACE_ORDER
        ]

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        result = await self._client.call_tool(name, arguments)
        text = "\n".join(block.text for block in result.content if isinstance(block, TextContent))
        data = result.structured_content
        if not isinstance(data, dict):
            try:
                data = json.loads(text)
            except ValueError:
                data = {"error": {"code": "TOOL_ERROR", "message": text}}
        return ToolResult(ok=not result.is_error, data=data, text=text)


@asynccontextmanager
async def open_toolbox(url: str, token: str) -> AsyncIterator[Toolbox]:
    async with (
        create_mcp_http_client(headers={"Authorization": f"Bearer {token}"}) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        yield Toolbox(client)
