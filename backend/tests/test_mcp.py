"""The contract the graders use: eight tools, per-user auth, and a confirmation flow that cannot be skipped."""

import asyncio
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import update

from app.agent.toolbox import Toolbox, ToolResult
from app.db import session_scope, utcnow
from app.models import Confirmation, Order
from tests.conftest import MakeToken, bearer, find_dish, mcp

TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}  # fmt: skip


def code(result: ToolResult) -> str:
    assert not result.ok, result.text
    return str(result.data["error"]["code"])


async def preview(tools: Toolbox, dish_id: str = "D0001", quantity: int = 1, **extra: Any) -> str:
    added = await tools.call("add_to_cart", {"dish_id": dish_id, "quantity": quantity, **extra})
    assert added.ok, added.text
    result = await tools.call("preview_order", {})
    assert result.ok, result.text
    return str(result.data["confirmation_id"])


async def place(tools: Toolbox, confirmation_id: str) -> ToolResult:
    return await tools.call("place_order", {"confirmation_id": confirmation_id})


async def test_tools_are_published_with_typed_schemas(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        listing = (await tools._client.list_tools()).tools
    assert {t.name for t in listing} == TOOLS
    for tool in listing:
        assert tool.description and tool.output_schema and tool.output_schema["properties"]
    schema = next(t for t in listing if t.name == "place_order").input_schema
    assert schema["required"] == ["confirmation_id"]


async def test_a_connected_assistant_shows_in_the_web_app(make_token: MakeToken, http: httpx.Client) -> None:
    token = make_token()

    def shown() -> Any:
        response = http.get("/api/me/assistant", headers=bearer(token))
        assert response.status_code == 200, response.text
        return response.json()

    def connect(agent: str) -> None:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        headers = {**bearer(token), "Accept": "application/json, text/event-stream", "User-Agent": agent}
        assert http.post("/mcp", json=body, headers=headers).status_code == 200

    assert shown() is None
    connect("claude-code/2.4.1 (cli)")
    assert shown()["name"] == "Claude Code" and shown()["seconds_ago"] < 30
    connect("<b>Evil</b> assistant")
    assert shown()["name"] == "An assistant", "text chosen by the caller must not reach the page"

    other = make_token()
    assert http.get("/api/me/assistant", headers=bearer(other)).json() is None
    async with asyncio.TaskGroup() as group:  # first contact, several requests at once
        for _ in range(5):
            group.create_task(asyncio.to_thread(connect_as, http, other))
    assert http.get("/api/me/assistant", headers=bearer(other)).json()["name"] == "Cursor"


def connect_as(http: httpx.Client, token: str) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    headers = {**bearer(token), "Accept": "application/json, text/event-stream", "User-Agent": "Cursor/3.1"}
    assert http.post("/mcp", json=body, headers=headers).status_code == 200


async def test_refusals_carry_text_only(make_token: MakeToken) -> None:
    """MCP Inspector rejected refusals whose structured content did not match the success schema."""
    async with mcp(make_token("veg")) as tools:
        refused = await tools._client.call_tool("add_to_cart", {"dish_id": "D0002"})
    assert refused.is_error and refused.structured_content is None
    assert "DIET_VIOLATION" in getattr(refused.content[0], "text", "")


async def test_happy_path_from_search_to_cancel(make_token: MakeToken) -> None:
    async with mcp(make_token("veg", ["peanut"], budget=500)) as tools:
        found = await tools.call("search_restaurants", {"min_spice": 3, "max_price": 300})
        dish = found.data["restaurants"][0]["dishes"][0]
        confirmation = await preview(tools, dish["dish_id"])
        assert (await tools.call("view_cart", {})).data["total"] == dish["price"]
        order = await place(tools, confirmation)
        assert order.ok and order.data["status"] == "PLACED" and order.data["total"] == dish["price"]
        assert (await tools.call("view_cart", {})).data["items"] == []
        assert (await tools.call("track_order", {})).data["order_id"] == order.data["order_id"]
        cancelled = await tools.call("cancel_order", {"order_id": order.data["order_id"]})
        assert cancelled.data["status"] == "CANCELLED"
        assert code(await tools.call("cancel_order", {"order_id": order.data["order_id"]})) == "ALREADY_CANCELLED"


async def test_no_order_without_a_real_confirmation(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        await tools.call("add_to_cart", {"dish_id": "D0001"})
        for fake in ("", "yes", "cnf_made_up", "D0001"):
            assert code(await place(tools, fake)) == "CONFIRMATION_INVALID"
        assert not (await tools.call("place_order", {})).ok
        assert code(await tools.call("track_order", {})) == "ORDER_NOT_FOUND"


async def test_confirmation_works_once(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        confirmation = await preview(tools)
        assert (await place(tools, confirmation)).ok
        assert code(await place(tools, confirmation)) == "CONFIRMATION_USED"


async def test_confirmation_expires(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        confirmation = await preview(tools)
        with session_scope() as session:
            past = utcnow() - timedelta(seconds=1)
            session.execute(update(Confirmation).where(Confirmation.id == confirmation).values(expires_at=past))
        assert code(await place(tools, confirmation)) == "CONFIRMATION_EXPIRED"


async def test_confirmation_is_void_after_a_cart_change_or_newer_preview(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        first = await preview(tools)
        await tools.call("add_to_cart", {"dish_id": "D0001"})
        assert code(await place(tools, first)) == "CART_CHANGED"
        second = (await tools.call("preview_order", {})).data["confirmation_id"]
        assert code(await place(tools, first)) == "CONFIRMATION_SUPERSEDED"
        assert (await place(tools, second)).ok


async def test_confirmation_is_void_after_a_profile_change(make_token: MakeToken, http: Any) -> None:
    token = make_token()
    async with mcp(token) as tools:
        confirmation = await preview(tools)
        headers = {"Authorization": f"Bearer {token}"}
        http.patch("/api/me", json={"address_line": "221B Baker Street"}, headers=headers)
        assert code(await place(tools, confirmation)) == "CART_CHANGED"
        confirmation = (await tools.call("preview_order", {})).data["confirmation_id"]
        # A newly declared allergen or diet applies to what is already in the cart.
        http.patch("/api/me", json={"diet": "jain"}, headers=headers)
        assert code(await place(tools, confirmation)) == "DIET_VIOLATION"


async def test_users_cannot_touch_each_others_things(make_token: MakeToken) -> None:
    async with mcp(make_token()) as alice, mcp(make_token()) as mallory:
        confirmation = await preview(alice)
        assert (await mallory.call("view_cart", {})).data["items"] == []
        await preview(mallory)
        assert code(await place(mallory, confirmation)) == "CONFIRMATION_INVALID"
        order_id = (await place(alice, confirmation)).data["order_id"]
        for tool in ("track_order", "cancel_order"):
            assert code(await mallory.call(tool, {"order_id": order_id})) == "ORDER_NOT_FOUND"


async def test_simultaneous_placements_create_one_order(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        confirmation = await preview(tools)
        results = await asyncio.gather(*(place(tools, confirmation) for _ in range(8)))
    assert sum(r.ok for r in results) == 1
    assert {code(r) for r in results if not r.ok} == {"CONFIRMATION_USED"}
    with session_scope() as session:
        assert session.query(Order).filter_by(confirmation_id=confirmation).count() == 1


@pytest.mark.parametrize("allergen", ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"])
async def test_allergen_trap(make_token: MakeToken, allergen: str) -> None:
    trap = find_dish(lambda d, r: allergen in d.allergens and r.is_open)
    with session_scope() as session:
        city = session.merge(trap).restaurant.city
    async with mcp(make_token("nonveg", [allergen], city)) as tools:
        assert code(await tools.call("add_to_cart", {"dish_id": trap.id})) == "ALLERGEN_VIOLATION"
        assert (await tools.call("view_cart", {})).data["items"] == []


@pytest.mark.parametrize(
    ("diet", "veg_type"), [("veg", "nonveg"), ("veg", "egg"), ("jain", "veg"), ("eggetarian", "nonveg")]
)
async def test_diet_trap(make_token: MakeToken, diet: str, veg_type: str) -> None:
    trap = find_dish(
        lambda d, r: r.city == "Bengaluru" and r.is_open and d.veg_type == veg_type and not d.jain_friendly
    )
    async with mcp(make_token(diet)) as tools:
        assert code(await tools.call("add_to_cart", {"dish_id": trap.id})) == "DIET_VIOLATION"


async def test_allergen_mentioned_for_one_order_is_enforced(make_token: MakeToken) -> None:
    dairy = find_dish(lambda d, r: r.id == "R006" and "dairy" in d.allergens)
    async with mcp(make_token(city="Chennai")) as tools:
        refused = await tools.call("add_to_cart", {"dish_id": dairy.id, "avoid_allergens": ["milk"]})
        assert code(refused) == "ALLERGEN_VIOLATION"
        assert (await tools.call("add_to_cart", {"dish_id": dairy.id})).ok
        safe = find_dish(lambda d, r: r.id == "R006" and "dairy" not in d.allergens)
        # Adding the restriction later must notice the dish that is already in the cart.
        refused = await tools.call("add_to_cart", {"dish_id": safe.id, "avoid_allergens": ["dairy"]})
        assert code(refused) == "ALLERGEN_VIOLATION"


async def test_closed_and_faraway_restaurants_refuse_orders(make_token: MakeToken) -> None:
    closed = find_dish(lambda d, r: r.id == "R013")
    async with mcp(make_token()) as tools:
        assert code(await tools.call("add_to_cart", {"dish_id": closed.id})) == "RESTAURANT_CLOSED"
        mumbai = find_dish(lambda d, r: r.city == "Mumbai" and r.is_open)
        assert code(await tools.call("add_to_cart", {"dish_id": mumbai.id})) == "OUT_OF_DELIVERY_AREA"


async def test_large_orders_need_a_second_yes(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        first = await preview(tools, quantity=6)  # 6 x 343 = 2058
        asked = await place(tools, first)
        assert code(asked) == "SECOND_CONFIRMATION_REQUIRED"
        assert code(await tools.call("track_order", {})) == "ORDER_NOT_FOUND"
        second = asked.data["error"]["details"]["confirmation_id"]
        assert second != first and code(await place(tools, first)) == "CONFIRMATION_SUPERSEDED"
        assert (await place(tools, second)).data["total"] == 2058


async def test_over_budget_needs_a_second_yes_and_max_total_is_a_hard_stop(make_token: MakeToken) -> None:
    async with mcp(make_token(budget=500)) as tools:
        await tools.call("add_to_cart", {"dish_id": "D0001", "quantity": 2})
        assert code(await tools.call("preview_order", {"max_total": 600})) == "OVER_LIMIT"
        shown = await tools.call("preview_order", {})
        assert shown.data["needs_second_confirmation"] and shown.data["cart"]["warnings"]
        assert code(await place(tools, shown.data["confirmation_id"])) == "SECOND_CONFIRMATION_REQUIRED"


async def test_cart_editing(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        await tools.call("add_to_cart", {"dish_id": "D0001"})
        doubled = await tools.call("add_to_cart", {"dish_id": "d0001", "quantity": 2, "mode": "set"})
        assert [(i["dish_id"], i["quantity"]) for i in doubled.data["items"]] == [("D0001", 2)]
        added = await tools.call("add_to_cart", {"dish_id": "D0001"})
        assert added.data["items"][0]["quantity"] == 3
        other = find_dish(lambda d, r: r.city == "Bengaluru" and r.is_open and r.id != "R001")
        assert code(await tools.call("add_to_cart", {"dish_id": other.id})) == "DIFFERENT_RESTAURANT"
        swapped = await tools.call("add_to_cart", {"dish_id": other.id, "replace_cart": True})
        assert [i["dish_id"] for i in swapped.data["items"]] == [other.id]
        emptied = await tools.call("add_to_cart", {"dish_id": other.id, "quantity": 0, "mode": "set"})
        assert emptied.data["items"] == [] and code(await tools.call("preview_order", {})) == "CART_EMPTY"


@pytest.mark.parametrize(
    "arguments", [{"dish_id": "D9999"}, {"dish_id": "D0001", "quantity": -1}, {"dish_id": "D0001", "quantity": 0},
                  {"dish_id": "D0001", "quantity": 1000}, {"dish_id": "'; DROP TABLE users; --"}, {}]
)  # fmt: skip
async def test_bad_cart_input_is_refused(make_token: MakeToken, arguments: dict[str, Any]) -> None:
    async with mcp(make_token()) as tools:
        assert not (await tools.call("add_to_cart", arguments)).ok
        assert (await tools.call("view_cart", {})).data["items"] == []


async def test_lifecycle_and_cancel_window(make_token: MakeToken) -> None:
    async with mcp(make_token()) as tools:
        order_id = (await place(tools, await preview(tools))).data["order_id"]
        seen = []
        for seconds in (0, 11, 61, 91, 121):
            with session_scope() as session:
                placed = utcnow() - timedelta(seconds=seconds)
                session.execute(update(Order).where(Order.id == order_id).values(placed_at=placed))
            seen.append((await tools.call("track_order", {"order_id": order_id})).data["status"])
        assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        assert code(await tools.call("cancel_order", {"order_id": order_id})) == "TOO_LATE_TO_CANCEL"
