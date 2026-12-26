"""Preview, confirmation, placement and the order lifecycle.

`place_order` is reachable only through a confirmation id that this module issued for the exact cart,
address, diet and allergens the user was shown. That check is code, so no prompt can talk its way past it.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_settings
from app.db import utcnow
from app.domain.cart import (
    assert_sellable,
    avoid_for,
    cart_total,
    cart_view,
    clear_cart,
    load_cart,
    second_confirmation_reasons,
)
from app.domain.errors import DomainError
from app.models import Cart, Confirmation, Order, OrderItem, User
from app.schemas import OrderLine, OrderStatus, OrderView, PreviewResult, StatusEvent

CANCELLABLE = (OrderStatus.PLACED, OrderStatus.ACCEPTED)
ORDER_LOADS = (joinedload(Order.restaurant), selectinload(Order.items))


@dataclass(frozen=True)
class Placement:
    """Either an order, or (after a first yes to a large order) a fresh preview needing a second yes."""

    order: OrderView | None = None
    ask_again: PreviewResult | None = None


def delivery_address(user: User) -> str:
    return f"{user.address_line}, {user.locality}, {user.city}"


def _fingerprint(user: User, cart: Cart) -> str:
    facts = {
        "cart": cart.id,
        "version": cart.version,
        "items": sorted((i.dish_id, i.quantity, i.dish.price) for i in cart.items),
        "address": delivery_address(user),
        "diet": user.diet,
        "avoid": avoid_for(user, cart),
        "budget": user.budget,
    }
    return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()


def _check_cart(user: User, cart: Cart) -> None:
    if not cart.items:
        raise DomainError("CART_EMPTY", "The cart is empty. Add a dish first.")
    avoid = avoid_for(user, cart)
    for item in cart.items:
        assert_sellable(user, item.dish, avoid)


def _issue(session: Session, user: User, cart: Cart, *, is_second: bool) -> PreviewResult:
    now = utcnow()
    session.execute(
        update(Confirmation)
        .where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None), Confirmation.voided_at.is_(None))
        .values(voided_at=now)
    )
    total = cart_total(cart)
    reasons = second_confirmation_reasons(total, user.budget)
    confirmation = Confirmation(
        user_id=user.id,
        fingerprint=_fingerprint(user, cart),
        total=total,
        extra_reasons=reasons,
        is_second=is_second,
        created_at=now,
        expires_at=now + timedelta(seconds=get_settings().confirmation_ttl_seconds),
    )
    session.add(confirmation)
    session.flush()
    if is_second:
        next_step = f"NOT placed yet. {'. '.join(reasons)}. Ask the user once more, then use this new id."
    elif reasons:
        next_step = f"Show this to the user and warn them: {'. '.join(reasons)}. They will be asked twice."
    else:
        next_step = "Show this to the user and wait for a clear yes before calling place_order."
    return PreviewResult(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        cart=cart_view(user, cart),
        delivery_address=delivery_address(user),
        needs_second_confirmation=bool(reasons),
        second_confirmation_reasons=reasons,
        next_step=next_step,
    )


def preview_order(session: Session, user: User, max_total: int | None = None) -> PreviewResult:
    cart = load_cart(session, user, lock=True)
    _check_cart(user, cart)
    total = cart_total(cart)
    if max_total is not None and total > max_total:
        raise DomainError(
            "OVER_LIMIT",
            f"The cart totals ₹{total}, above the ₹{max_total} the user asked for. Change the cart or ask the user.",
            total=total,
            max_total=max_total,
        )
    return _issue(session, user, cart, is_second=False)


def place_order(session: Session, user: User, confirmation_id: str) -> Placement:
    cart = load_cart(session, user, lock=True)
    confirmation = session.scalars(
        select(Confirmation).where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
    ).one_or_none()
    now = utcnow()
    # Another user's id gets the same answer as a made-up one.
    if confirmation is None:
        raise DomainError("CONFIRMATION_INVALID", "Unknown confirmation id. Call preview_order first.")
    if confirmation.used_at is not None:
        raise DomainError("CONFIRMATION_USED", "This confirmation id was already used. It cannot order twice.")
    if confirmation.voided_at is not None:
        raise DomainError("CONFIRMATION_SUPERSEDED", "A newer preview replaced this one. Use the latest id.")
    if confirmation.expires_at <= now:
        raise DomainError("CONFIRMATION_EXPIRED", "This confirmation id has expired. Preview the order again.")
    _check_cart(user, cart)
    if confirmation.fingerprint != _fingerprint(user, cart):
        raise DomainError(
            "CART_CHANGED", "The cart or profile changed after the preview. Preview again and ask the user."
        )

    if confirmation.extra_reasons and not confirmation.is_second:
        return Placement(ask_again=_issue(session, user, cart, is_second=True))

    confirmation.used_at = now
    view = cart_view(user, cart)
    assert view.eta_minutes is not None
    order = Order(
        user_id=user.id,
        restaurant_id=cart.items[0].dish.restaurant_id,
        restaurant=cart.items[0].dish.restaurant,
        confirmation_id=confirmation.id,
        delivery_address=delivery_address(user),
        total=confirmation.total,
        eta_minutes=view.eta_minutes,
        placed_at=now,
        items=[
            OrderItem(dish_id=i.dish_id, name=i.dish.name, unit_price=i.dish.price, quantity=i.quantity)
            for i in cart.items
        ],
    )
    session.add(order)
    clear_cart(session, cart)
    return Placement(order=order_view(order, now))


def _stage_starts(order: Order) -> list[tuple[OrderStatus, datetime]]:
    settings = get_settings()
    offsets = (
        (OrderStatus.PLACED, 0),
        (OrderStatus.ACCEPTED, settings.sim_accepted_after),
        (OrderStatus.PREPARING, settings.sim_preparing_after),
        (OrderStatus.OUT_FOR_DELIVERY, settings.sim_out_for_delivery_after),
        (OrderStatus.DELIVERED, settings.sim_delivered_after),
    )
    return [(status, order.placed_at + timedelta(seconds=seconds)) for status, seconds in offsets]


def order_view(order: Order, now: datetime | None = None) -> OrderView:
    """The simulator: status is a pure function of elapsed time, so restarts never lose or stall an order."""
    until = order.cancelled_at or now or utcnow()
    timeline = [StatusEvent(status=s, at=at) for s, at in _stage_starts(order) if at <= until]
    can_cancel = order.cancelled_at is None and timeline[-1].status in CANCELLABLE
    if order.cancelled_at is not None:
        timeline.append(StatusEvent(status=OrderStatus.CANCELLED, at=order.cancelled_at))
    return OrderView(
        order_id=order.id,
        status=timeline[-1].status,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name,
        items=[
            OrderLine(dish_id=i.dish_id, name=i.name, quantity=i.quantity, unit_price=i.unit_price) for i in order.items
        ],
        total=order.total,
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        timeline=timeline,
        can_cancel=can_cancel,
    )


def list_orders(session: Session, user: User, limit: int = 20) -> list[OrderView]:
    statement = (
        select(Order)
        .where(Order.user_id == user.id)
        .options(*ORDER_LOADS)
        .order_by(Order.placed_at.desc())
        .limit(limit)
    )
    return [order_view(order) for order in session.scalars(statement)]


def _find_order(session: Session, user: User, order_id: str | None, *, lock: bool = False) -> Order:
    statement = select(Order).where(Order.user_id == user.id).options(*ORDER_LOADS)
    if order_id:
        statement = statement.where(Order.id == order_id)
    if lock:
        statement = statement.with_for_update(of=Order)
    order = session.scalars(statement.order_by(Order.placed_at.desc()).limit(1)).one_or_none()
    if order is None:
        raise DomainError("ORDER_NOT_FOUND", "No such order for this user.", status=404)
    return order


def track_order(session: Session, user: User, order_id: str | None = None) -> OrderView:
    return order_view(_find_order(session, user, order_id))


def cancel_order(session: Session, user: User, order_id: str) -> OrderView:
    order = _find_order(session, user, order_id, lock=True)
    current = order_view(order)
    if current.status is OrderStatus.CANCELLED:
        raise DomainError("ALREADY_CANCELLED", "This order is already cancelled.")
    if not current.can_cancel:
        raise DomainError(
            "TOO_LATE_TO_CANCEL",
            f"The order is {current.status}. It can be cancelled only before the kitchen starts preparing it.",
            status_now=current.status,
        )
    order.cancelled_at = utcnow()
    session.flush()
    return order_view(order)
