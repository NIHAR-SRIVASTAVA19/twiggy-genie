"""One process: REST API, MCP server at /mcp, Genie chat, and the built web app."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api import auth, chat, commerce
from app.config import get_settings
from app.db import session_scope
from app.domain.errors import DomainError
from app.mcp_server import build_mcp_app, caller_agent, server
from app.seed import prepare_database

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class McpMount:
    """Sends /mcp to the MCP app and everything else on. A plain mount would redirect /mcp to /mcp/."""

    def __init__(self, app: ASGIApp, mcp_app: ASGIApp) -> None:
        self._app = app
        self._mcp_app = mcp_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
            caller_agent.set(Headers(scope=scope).get("user-agent", ""))
            await self._mcp_app({**scope, "path": "/mcp", "raw_path": b"/mcp"}, receive, send)
        else:
            await self._app(scope, receive, send)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with session_scope() as session:
        prepare_database(session, get_settings().data_dir)
    async with server.session_manager.run():
        yield


def create_app() -> FastAPI:
    app = FastAPI(title="Twiggy", version="1.0.0", lifespan=lifespan)
    app.add_middleware(McpMount, mcp_app=build_mcp_app())
    # Any origin may call with a bearer token. Cookies are SameSite=Strict and never allowed cross-origin.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id", "WWW-Authenticate"],
    )

    @app.exception_handler(DomainError)
    async def on_domain_error(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse({"error": error.as_dict()}, status_code=error.status)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(commerce.router)
    app.include_router(chat.router)

    static = get_settings().static_dir
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True), name="web")
    return app


app = create_app()
