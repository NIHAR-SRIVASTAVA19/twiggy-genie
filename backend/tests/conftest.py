"""Tests run against a real server on a real port, over real HTTP and the real MCP client."""

import os
import socket
import tempfile
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

# Settings are read once at import, so the environment is prepared first.
_TMP = Path(tempfile.mkdtemp(prefix="twiggy-test-"))
with socket.socket() as _probe:
    _probe.bind(("127.0.0.1", 0))
    PORT = _probe.getsockname()[1]
# TEST_DATABASE_URL may contain {worker}, because parallel workers each need their own database.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
_SQLITE_URL = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ.update(
    ENVIRONMENT="test",
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL", _SQLITE_URL).replace("{worker}", _WORKER),
    PORT=str(PORT),
    LLM_API_KEY="",
    LLM_MODEL="",
    MCP_URL="",
)

import httpx  # noqa: E402
import pytest  # noqa: E402
import uvicorn  # noqa: E402

from app.agent.toolbox import Toolbox, open_toolbox  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Dish, Restaurant  # noqa: E402

BASE_URL = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="session", autouse=True)
def live_server() -> Iterator[None]:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 60
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("Test server did not start")
        time.sleep(0.05)
    yield
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def http() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        yield client


MakeToken = Callable[..., str]


@pytest.fixture
def make_token(http: httpx.Client) -> MakeToken:
    def make(diet: str = "nonveg", allergens: list[str] | None = None, city: str = "Bengaluru", **extra: Any) -> str:
        body = {"diet": diet, "allergens": allergens or [], "city": city, **extra}
        response = http.post("/api/eval/token", json=body)
        assert response.status_code == 200, response.text
        return str(response.json()["token"])

    return make


@asynccontextmanager
async def mcp(token: str) -> AsyncIterator[Toolbox]:
    async with open_toolbox(f"{BASE_URL}/mcp", token) as toolbox:
        yield toolbox


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def find_dish(where: Callable[[Dish, Restaurant], bool]) -> Dish:
    """First dish in the catalogue with the wanted properties."""
    with session_scope() as session:
        for dish in session.query(Dish).order_by(Dish.id):
            if where(dish, dish.restaurant):
                return dish
    raise AssertionError("No dish in the dataset has these properties")
