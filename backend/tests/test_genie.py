"""Genie's code-level rules, driven by a scripted stand-in for the model so they are deterministic."""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.agent.llm import Completion, Message, TextDelta, ToolCall, get_model
from app.main import app
from tests.conftest import MakeToken, bearer

Step = str | list[tuple[str, dict[str, Any]]]


class ScriptedModel:
    """Replies with a fixed list of steps: a string is text, a list is tool calls."""

    def __init__(self, *steps: Step) -> None:
        self._steps = list(steps)
        self.tools_offered: list[set[str]] = []
        self.systems: list[str] = []

    async def stream(
        self, messages: list[Message], tools: list[dict[str, Any]]
    ) -> AsyncIterator[TextDelta | Completion]:
        self.tools_offered.append({t["function"]["name"] for t in tools})
        self.systems.append(messages[0]["content"])
        step = self._steps.pop(0)
        if isinstance(step, str):
            yield TextDelta(step)
            yield Completion({"role": "assistant", "content": step})
            return
        calls = [ToolCall(f"c{i}", name, json.dumps(args)) for i, (name, args) in enumerate(step)]
        raw = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}} for c in calls]
        yield Completion({"role": "assistant", "content": None, "tool_calls": raw}, calls)


class Chat:
    def __init__(self, http: httpx.Client, token: str) -> None:
        self._http, self._token = http, token
        self._conversation: str | None = None

    def say(
        self, message: str, *steps: Step, confirmation_id: str | None = None, expect_end: str = "done"
    ) -> tuple[list[dict[str, Any]], ScriptedModel]:
        model = ScriptedModel(*steps)
        app.dependency_overrides[get_model] = lambda: model
        body = {"message": message, "conversation_id": self._conversation, "confirmation_id": confirmation_id}
        response = self._http.post("/api/chat", json=body, headers=bearer(self._token))
        assert response.status_code == 200, response.text
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        self._conversation = events[0]["conversation_id"]
        assert events[-1]["type"] == expect_end, events[-1]
        return events, model

    def orders(self) -> list[dict[str, Any]]:
        return list(self._http.get("/api/orders", headers=bearer(self._token)).json())


@pytest.fixture
def chat(http: httpx.Client, make_token: MakeToken) -> Any:
    yield Chat(http, make_token())
    app.dependency_overrides.pop(get_model, None)


ADD: Step = [("add_to_cart", {"dish_id": "D0001"})]
PREVIEW: Step = [("preview_order", {})]


def of(events: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == kind]


def test_order_is_placed_only_after_a_yes(chat: Chat) -> None:
    events, model = chat.say("a mysore masala dosa", ADD, PREVIEW, "Shall I place it?")
    assert of(events, "preview") and chat.orders() == []
    assert "place_order" not in set().union(*model.tools_offered)
    events, model = chat.say("yes")
    assert of(events, "order")[0]["order"]["status"] == "PLACED" and len(chat.orders()) == 1
    assert "Order placed!" in of(events, "token")[0]["text"] and not model.systems, "reported without the model"


def test_genie_is_not_shown_as_a_connected_assistant(chat: Chat, http: httpx.Client) -> None:
    chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")
    assert http.get("/api/me/assistant", headers=bearer(chat._token)).json() is None


def test_model_cannot_place_an_order_itself(chat: Chat) -> None:
    _, _ = chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")
    chat.say("tell me a joke", [("place_order", {"confirmation_id": "anything"})], "No luck.")
    assert chat.orders() == []


def test_a_yes_only_answers_the_preview_just_shown(chat: Chat) -> None:
    chat.say("yes", "Yes to what?")
    chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")
    chat.say("is it spicy?", "Quite. Want a drink too?")
    chat.say("yes", "Which drink?")
    assert chat.orders() == []


def test_qualified_yes_is_an_edit(chat: Chat) -> None:
    chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")
    double: Step = [("add_to_cart", {"dish_id": "D0001", "quantity": 2, "mode": "set"})]
    chat.say("yes but make it two", double, PREVIEW, "Two now. Shall I place it?")
    assert chat.orders() == []
    events, _ = chat.say("haan kar do")
    assert "Order ho gaya!" in of(events, "token")[0]["text"]
    assert [i["quantity"] for i in chat.orders()[0]["items"]] == [2]


def test_skipped_preview_is_added_by_code(chat: Chat) -> None:
    events, _ = chat.say("a dosa", ADD, "Added.")
    assert of(events, "preview") and "Shall I place it?" in of(events, "token")[-1]["text"]
    chat.say("yes", "Done")
    assert len(chat.orders()) == 1


def test_large_order_is_asked_twice(chat: Chat) -> None:
    chat.say("6 dosas", [("add_to_cart", {"dish_id": "D0001", "quantity": 6})], PREVIEW, "₹2058. Shall I?")
    events, _ = chat.say("yes")
    assert chat.orders() == [] and of(events, "preview") and "above ₹2000" in of(events, "token")[0]["text"]
    chat.say("yes", "Placed")
    assert len(chat.orders()) == 1


def test_confirm_button_must_match_the_live_preview(chat: Chat) -> None:
    events, _ = chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")
    chat.say("Yes, place it", "Hmm", confirmation_id="cnf_stale")
    assert chat.orders() == []
    events, _ = chat.say("again please", PREVIEW, "Shall I place it?")
    live = of(events, "preview")[0]["preview"]["confirmation_id"]
    chat.say("Yes, place it", "Placed", confirmation_id=live)
    assert len(chat.orders()) == 1


def test_allergen_stated_in_chat_is_enforced_even_if_the_model_forgets(chat: Chat) -> None:
    # D0003 Rava Upma contains gluten and tree nut.
    events, _ = chat.say("rava upma, I'm allergic to nuts", [("add_to_cart", {"dish_id": "D0003"})], "Sorry, no.")
    refused = of(events, "tool")[-1]
    assert refused["status"] == "refused" and "tree nut" in refused["summary"]


def test_spending_limit_is_enforced_even_if_the_model_forgets(chat: Chat) -> None:
    events, _ = chat.say("a dosa under 300", ADD, PREVIEW, "That is over your limit.")  # D0001 costs 343
    assert "₹343" in of(events, "tool")[-1]["summary"] and not of(events, "preview")
    chat.say("yes", "Raise the limit or pick another?")
    assert chat.orders() == []
    chat.say("ok up to 400", PREVIEW, "Shall I place it?")
    chat.say("yes", "Placed")
    events, _ = chat.say("another two", [("add_to_cart", {"dish_id": "D0001", "quantity": 2})], PREVIEW, "Shall I?")
    assert of(events, "preview"), "the first order's limit must not carry over to the next one"


def test_profile_budget_asks_twice_but_never_blocks_the_preview(http: httpx.Client, make_token: MakeToken) -> None:
    """Found in the browser: the model passed the profile budget as a hard limit, so Review order was refused."""
    chat = Chat(http, make_token(budget=300))
    capped: Step = [("preview_order", {"max_total": 300})]
    try:
        chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")  # D0001 costs 343
        events, _ = chat.say("please preview my order", capped, "Shall I place it?")
        assert of(events, "preview")
        chat.say("yes")
        assert chat.orders() == []
        chat.say("yes")
        assert len(chat.orders()) == 1
        events, _ = chat.say("a dosa, budget 300", ADD, capped, "That is over your limit.")
        assert not of(events, "preview"), "a limit stated in the chat is still strict"
    finally:
        app.dependency_overrides.pop(get_model, None)


def test_a_failed_turn_does_not_forget_what_the_user_said(chat: Chat) -> None:
    """Found by the evals: a rate-limited turn lost "under 300", and the retry previewed a ₹343 dish."""
    events, _ = chat.say("a dosa under 300, no peanuts", expect_end="error")  # no scripted steps, so the model fails
    events, model = chat.say("try again", ADD, PREVIEW, "That is over your limit.")
    assert not of(events, "preview") and "₹343" in of(events, "tool")[-1]["summary"]
    assert of(events, "tool")[0]["arguments"]["avoid_allergens"] == ["peanut"]
    assert '"also_avoid_from_this_chat": ["peanut"]' in model.systems[0]


def test_search_results_reach_the_screen_as_dish_cards(chat: Chat) -> None:
    found, _ = chat.say("dosa, no peanuts", [("search_restaurants", {"query": "dosa"})], "Which one?")
    choices = of(found, "dishes")[0]["choices"]
    assert choices["exact"] and choices["avoid_allergens"] == ["peanut"]
    assert 1 < len(choices["dishes"]) <= 6 and len({d["restaurant_id"] for d in choices["dishes"]}) > 1
    assert all("peanut" not in d["allergens"] and d["price"] and d["restaurant_name"] for d in choices["dishes"])
    other, _ = chat.say("tea", [("search_restaurants", {"query": "tea"})], "No tea.")
    assert of(other, "dishes")[0]["choices"]["exact"] is False
    nothing, _ = chat.say("under 20", [("search_restaurants", {"max_price": 20})], "Nothing.")
    assert not of(nothing, "dishes")


def test_usual_comes_from_this_users_past_orders(chat: Chat) -> None:
    chat.say("a dosa", ADD, PREVIEW, "Shall I place it?")
    chat.say("yes", "Placed")
    _, model = chat.say("my usual please", "Your usual?")
    assert "Mysore Masala Dosa (D0001) from Chaat Hub 1 (R001), ordered 1 time" in model.systems[0]


def test_conversations_are_private(chat: Chat, http: httpx.Client, make_token: MakeToken) -> None:
    chat.say("hi", "Hello")
    body = {"message": "hi", "conversation_id": chat._conversation}
    assert http.post("/api/chat", json=body, headers=bearer(make_token())).status_code == 404
