"""One chat turn: decide what code must decide, let the model use the tools, stream what happens."""

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from app.agent.llm import ChatModel, Completion, Message, TextDelta
from app.agent.prompt import build_system_prompt
from app.agent.toolbox import PLACE_ORDER, Toolbox, ToolResult
from app.agent.understanding import is_plain_yes, stated_allergens, stated_limit
from app.schemas import CartView, ProfileView

MAX_STEPS = 8
FULL_TURNS_KEPT = 2  # older turns keep their words but drop bulky tool results
MAX_HISTORY_MESSAGES = 60
AVOID_AWARE_TOOLS = ("search_restaurants", "add_to_cart")

Event = dict[str, Any]


@dataclass
class ChatState:
    """What a conversation remembers between turns."""

    messages: list[Message] = field(default_factory=list)
    # Set only while the previous reply showed a preview, so a yes always answers that preview.
    pending_confirmation_id: str | None = None
    order_starts_at: int = 0


@dataclass
class Turn:
    profile: ProfileView
    usuals: list[str]
    state: ChatState
    toolbox: Toolbox
    model: ChatModel


def _recent_history(messages: list[Message]) -> list[Message]:
    user_positions = [i for i, m in enumerate(messages) if m["role"] == "user"]
    cutoff = user_positions[-FULL_TURNS_KEPT] if len(user_positions) >= FULL_TURNS_KEPT else 0
    older = [
        {"role": m["role"], "content": m["content"]}
        for m in messages[:cutoff]
        if m["role"] in ("user", "assistant") and m.get("content")
    ]
    return older[-MAX_HISTORY_MESSAGES:] + messages[cutoff:]


def _parse_arguments(raw: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw or "{}")
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _preview_text(preview: dict[str, Any]) -> str:
    cart = preview["cart"]
    items = ", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])
    warning = "".join(f" {reason}." for reason in preview["second_confirmation_reasons"])
    return (
        f"Your order from {cart['restaurant']['name']}: {items}. Total ₹{cart['total']}, about "
        f"{cart['eta_minutes']} minutes to {preview['delivery_address']}.{warning} Shall I place it?"
    )


async def _run_tool(
    turn: Turn, call_id: str, name: str, arguments: dict[str, Any], results: list[ToolResult]
) -> AsyncIterator[Event]:
    yield {"type": "tool", "id": call_id, "name": name, "arguments": arguments, "status": "running"}
    started = time.perf_counter()
    result = await turn.toolbox.call(name, arguments)
    results.append(result)
    yield {
        "type": "tool",
        "id": call_id,
        "name": name,
        "arguments": arguments,
        "status": "ok" if result.ok else "refused",
        "summary": _summarise(name, result),
        "ms": round((time.perf_counter() - started) * 1000),
    }
    if not result.ok:
        return
    if name in ("add_to_cart", "view_cart"):
        yield {"type": "cart", "cart": result.data}
    elif name == "preview_order":
        yield {"type": "preview", "preview": result.data}
        yield {"type": "cart", "cart": result.data["cart"]}
    elif name in (PLACE_ORDER, "track_order", "cancel_order"):
        yield {"type": "order", "order": result.data}


def _summarise(name: str, result: ToolResult) -> str:
    data = result.data
    if not result.ok:
        return str(data.get("error", {}).get("message", "Refused"))
    match name:
        case "search_restaurants":
            return str(data["note"])
        case "get_menu":
            orderable = sum(d["orderable"] for d in data["dishes"])
            return f"{data['restaurant']['name']}: {orderable} of {len(data['dishes'])} dishes suit you"
        case "add_to_cart" | "view_cart":
            return f"{sum(i['quantity'] for i in data['items'])} in cart, ₹{data['total']}"
        case "preview_order":
            return f"₹{data['cart']['total']}, about {data['cart']['eta_minutes']} min. Waiting for a yes"
        case _:
            return f"Order {data['status'].replace('_', ' ').lower()}"


async def _place_pending(turn: Turn, confirmation_id: str, facts: list[dict[str, Any]]) -> AsyncIterator[Event]:
    """The only route to an order. The model is not involved, so it cannot be talked into one."""
    results: list[ToolResult] = []
    async for event in _run_tool(turn, "confirmed", PLACE_ORDER, {"confirmation_id": confirmation_id}, results):
        yield event
    result = results[0]
    if result.ok:
        facts.append({"event": "ORDER_PLACED", "order": result.data})
        turn.state.order_starts_at = len(turn.state.messages)
        return
    error = result.data["error"]
    facts.append({"event": "ORDER_NOT_PLACED", "code": error["code"], "why": error["message"]})
    if error["code"] == "SECOND_CONFIRMATION_REQUIRED":
        turn.state.pending_confirmation_id = error["details"]["confirmation_id"]
        yield {"type": "preview", "preview": result.data["preview"]}


async def run_turn(turn: Turn, message: str, confirm_id: str | None = None) -> AsyncIterator[Event]:
    """Handle one user message. `confirm_id` comes from the Confirm button and must match the live preview."""
    state = turn.state
    pending, state.pending_confirmation_id = state.pending_confirmation_id, None
    state.messages.append({"role": "user", "content": message})
    avoid = stated_allergens([m["content"] for m in state.messages if m["role"] == "user"])
    limit = stated_limit([m["content"] for m in state.messages[state.order_starts_at :] if m["role"] == "user"])

    facts: list[dict[str, Any]] = []
    said_yes = pending is not None and (confirm_id == pending if confirm_id else is_plain_yes(message))
    if pending and said_yes:
        async for event in _place_pending(turn, pending, facts):
            yield event

    cart = CartView.model_validate((await turn.toolbox.call("view_cart", {})).data)
    system = {"role": "system", "content": build_system_prompt(turn.profile, cart, turn.usuals, avoid, facts)}
    # Once a yes has been handled there is only an outcome to report, so no tools are offered.
    specs = [] if said_yes else await turn.toolbox.specs_for_model()

    unpreviewed_change = False
    input_tokens = output_tokens = 0
    for step in range(MAX_STEPS):
        completion: Completion | None = None
        offered = specs if step < MAX_STEPS - 1 else []
        async for part in turn.model.stream([system, *_recent_history(state.messages)], offered):
            if isinstance(part, TextDelta):
                yield {"type": "token", "text": part.text}
            else:
                completion = part
        if completion is None:
            raise RuntimeError("The model stream ended without a completion")
        input_tokens += completion.input_tokens
        output_tokens += completion.output_tokens
        state.messages.append(completion.message)
        if not completion.tool_calls:
            break
        for call in completion.tool_calls:
            arguments = _parse_arguments(call.arguments)
            if arguments is None or call.name == PLACE_ORDER:
                text = "Refused: arguments were not valid JSON, or this tool is not available to you."
            else:
                if avoid and call.name in AVOID_AWARE_TOOLS:
                    stated = arguments.get("avoid_allergens")
                    arguments["avoid_allergens"] = sorted({*(stated if isinstance(stated, list) else []), *avoid})
                if limit is not None and call.name == "preview_order":
                    arguments["max_total"] = limit
                results: list[ToolResult] = []
                async for event in _run_tool(turn, call.id, call.name, arguments, results):
                    yield event
                result = results[0]
                text = result.text
                if result.ok and call.name == "add_to_cart":
                    unpreviewed_change = bool(result.data["items"])
                    state.pending_confirmation_id = None
                elif result.ok and call.name == "preview_order":
                    unpreviewed_change = False
                    state.pending_confirmation_id = result.data["confirmation_id"]
            state.messages.append({"role": "tool", "tool_call_id": call.id, "content": text})

    if unpreviewed_change:
        # The model edited the cart but skipped the preview. The user still gets one before any yes counts.
        results = []
        capped = {} if limit is None else {"max_total": limit}
        async for event in _run_tool(turn, "auto_preview", "preview_order", capped, results):
            yield event
        if results[0].ok:
            state.pending_confirmation_id = results[0].data["confirmation_id"]
            text = _preview_text(results[0].data)
            state.messages.append({"role": "assistant", "content": text})
            yield {"type": "token", "text": f"\n\n{text}"}

    yield {"type": "usage", "input_tokens": input_tokens, "output_tokens": output_tokens}
