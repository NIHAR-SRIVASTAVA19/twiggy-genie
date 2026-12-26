"""Preference memory: what this user orders most, taken from their own past orders."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dish, Order, OrderItem, Restaurant, User


def usual_orders(session: Session, user: User, limit: int = 3) -> list[str]:
    times = func.count(func.distinct(Order.id))
    statement = (
        select(OrderItem.name, Dish.id, Restaurant.name, Restaurant.id, times)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Dish, Dish.id == OrderItem.dish_id)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(Order.user_id == user.id, Order.cancelled_at.is_(None), Restaurant.city == user.city)
        .group_by(OrderItem.name, Dish.id, Restaurant.name, Restaurant.id)
        .order_by(times.desc(), func.max(Order.placed_at).desc())
        .limit(limit)
    )
    return [
        f"{dish} ({dish_id}) from {place} ({place_id}), ordered {count} time{'s' if count > 1 else ''}"
        for dish, dish_id, place, place_id, count in session.execute(statement)
    ]
