"""Genie's connection to the Twiggy MCP server, using the user's own bearer token like any other client."""

import json
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp_types import TextContent
from starlette.types import ASGIApp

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
async def _connect(url: str, http: httpx2.AsyncClient) -> AsyncIterator[Toolbox]:
    async with http, Client(streamable_http_client(url, http_client=http)) as client:
        yield Toolbox(client)


def open_toolbox(url: str, token: str) -> AbstractAsyncContextManager[Toolbox]:
    """Connect to an MCP server over the network."""
    return _connect(url, create_mcp_http_client(headers=_bearer(token)))


def open_local_toolbox(app: ASGIApp, token: str) -> AbstractAsyncContextManager[Toolbox]:
    """Connect to the MCP server in this same process: same protocol and token check, no network hop.

    Serverless hosts have no local port to call, and their public address may sit behind a login.
    """
    http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), headers=_bearer(token), timeout=60)
    return _connect("http://twiggy.internal/mcp", http)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
