"""REST access to the same catalogue, cart and order services the MCP tools use."""

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import SessionDep, TokenDep, UserDep
from app.db import session_scope
from app.domain import cart as carts
from app.domain import catalogue, orders
from app.domain.catalogue import SearchFilters, SortBy
from app.domain.errors import DomainError
from app.domain.policy import normalise_allergens
from app.schemas import CartView, MenuResult, OrderStatus, OrderView, PreviewResult, SearchResult
from app.security import user_from_token

router = APIRouter(prefix="/api")
FINAL = (OrderStatus.DELIVERED, OrderStatus.CANCELLED)
# On Vercel, long responses have gone silent after about 60 seconds. Ending sooner makes browsers reconnect.
STREAM_SECONDS = 45


class CartEdit(BaseModel):
    dish_id: str = Field(max_length=20)
    quantity: int = Field(default=1, ge=0, le=carts.MAX_QUANTITY)
    mode: carts.EditMode = "add"
    replace_cart: bool = False
    avoid_allergens: Annotated[list[str], Field(max_length=20)] = Field(default_factory=list)


class PlaceBody(BaseModel):
    confirmation_id: str = Field(max_length=60)


class PlaceResponse(BaseModel):
    order: OrderView | None
    ask_again: PreviewResult | None


@router.get("/restaurants")
def search_restaurants(
    user: UserDep,
    session: SessionDep,
    query: Annotated[str | None, Query(max_length=100)] = None,
    cuisine: Annotated[str | None, Query(max_length=40)] = None,
    veg_only: bool = False,
    max_price: Annotated[int | None, Query(gt=0)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta_minutes: Annotated[int | None, Query(gt=0)] = None,
    min_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    max_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    avoid_allergens: Annotated[list[str] | None, Query()] = None,
    include_closed: bool = False,
    sort_by: SortBy = "best",
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> SearchResult:
    filters = SearchFilters(
        query=query,
        cuisine=cuisine,
        veg_only=veg_only,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        max_spice=max_spice,
        avoid_allergens=normalise_allergens(avoid_allergens or []),
        include_closed=include_closed,
        sort_by=sort_by,
        limit=limit,
    )
    return catalogue.search(session, user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: UserDep, session: SessionDep) -> MenuResult:
    return catalogue.get_menu(session, user, restaurant_id)


@router.get("/cart")
def view_cart(user: UserDep, session: SessionDep) -> CartView:
    return carts.cart_view(user, carts.load_cart(session, user))


@router.post("/cart/items")
def edit_cart(body: CartEdit, user: UserDep, session: SessionDep) -> CartView:
    return carts.edit_cart(
        session,
        user,
        body.dish_id,
        body.quantity,
        mode=body.mode,
        replace_cart=body.replace_cart,
        avoid_allergens=normalise_allergens(body.avoid_allergens),
    )


@router.delete("/cart")
def empty_cart(user: UserDep, session: SessionDep) -> CartView:
    cart = carts.load_cart(session, user, lock=True)
    carts.clear_cart(session, cart)
    return carts.cart_view(user, cart)


@router.post("/orders/preview")
def preview(user: UserDep, session: SessionDep) -> PreviewResult:
    return orders.preview_order(session, user)


@router.post("/orders", status_code=201)
def place(body: PlaceBody, user: UserDep, session: SessionDep) -> PlaceResponse:
    placement = orders.place_order(session, user, body.confirmation_id)
    return PlaceResponse(order=placement.order, ask_again=placement.ask_again)


@router.get("/orders")
def order_history(user: UserDep, session: SessionDep) -> list[OrderView]:
    return orders.list_orders(session, user)


@router.get("/orders/{order_id}")
def track(order_id: str, user: UserDep, session: SessionDep) -> OrderView:
    return orders.track_order(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, user: UserDep, session: SessionDep) -> OrderView:
    return orders.cancel_order(session, user, order_id)


def _load_order(token: str, order_id: str) -> OrderView:
    with session_scope() as session:
        user = user_from_token(session, token)
        if user is None:
            raise DomainError("NOT_AUTHENTICATED", "Log in to continue.", status=401)
        return orders.track_order(session, user, order_id)


@router.get("/orders/{order_id}/events")
async def order_events(order_id: str, token: TokenDep) -> StreamingResponse:
    """Server-sent events: one message per status change until the order is delivered or cancelled.

    A stream ends after `STREAM_SECONDS`. EventSource reconnects by itself, and each stream opens with the status.
    Pings in between let the web app notice a connection that stalled without closing.
    """
    # Resolved before streaming starts so a bad token or id is a normal 401 or 404.
    order = await run_in_threadpool(_load_order, token, order_id)

    async def stream() -> AsyncIterator[str]:
        view = order
        last: OrderStatus | None = None
        ends_at = time.monotonic() + STREAM_SECONDS
        yield "retry: 1000\n\n"
        while True:
            if view.status is not last:
                last = view.status
                yield f"data: {view.model_dump_json()}\n\n"
            else:
                yield "event: ping\ndata: {}\n\n"
            if view.status in FINAL or time.monotonic() >= ends_at:
                return
            await asyncio.sleep(2)
            view = await run_in_threadpool(_load_order, token, order_id)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
