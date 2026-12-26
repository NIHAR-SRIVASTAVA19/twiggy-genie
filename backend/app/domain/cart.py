"""Cart edits. Every edit re-checks diet, allergens, availability and the one-restaurant rule."""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_settings
from app.domain.catalogue import availability_problems, restaurant_view, user_point
from app.domain.errors import DomainError
from app.domain.policy import Diet, untracked_allergens, violations
from app.models import Cart, CartItem, Dish, User
from app.schemas import CartLine, CartView

MAX_QUANTITY = 50
EditMode = Literal["add", "set"]


def load_cart(session: Session, user: User, *, lock: bool = False) -> Cart:
    statement = (
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).joinedload(CartItem.dish).joinedload(Dish.restaurant))
        .execution_options(populate_existing=True)
    )
    if lock:
        # Serialises edits and order placement for one user, so two requests cannot interleave.
        statement = statement.with_for_update(of=Cart)
    return session.scalars(statement).one()


def avoid_for(user: User, cart: Cart) -> list[str]:
    return sorted({*user.allergens, *cart.avoid_allergens})


def cart_total(cart: Cart) -> int:
    return sum(item.quantity * item.dish.price for item in cart.items)


def second_confirmation_reasons(total: int, budget: int | None) -> list[str]:
    limit = get_settings().second_confirmation_above
    reasons = []
    if total > limit:
        reasons.append(f"The total of ₹{total} is above ₹{limit}")
    if budget is not None and total > budget:
        reasons.append(f"The total of ₹{total} is over your budget of ₹{budget}")
    return reasons


def cart_view(user: User, cart: Cart) -> CartView:
    total = cart_total(cart)
    avoid = avoid_for(user, cart)
    warnings = second_confirmation_reasons(total, user.budget)
    if unknown := untracked_allergens(avoid):
        names = ", ".join(unknown)
        warnings.append(f"Menus do not label {names}, so Twiggy cannot guarantee it is absent. Ask the restaurant.")
    restaurant = None
    eta = None
    if cart.items:
        restaurant = restaurant_view(cart.items[0].dish.restaurant, user_point(user))
        eta = max(item.dish.prep_minutes for item in cart.items) + restaurant.travel_minutes
    return CartView(
        restaurant=restaurant,
        items=[
            CartLine(
                dish_id=item.dish_id,
                name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.dish.price,
                line_total=item.quantity * item.dish.price,
                spice_level=item.dish.spice_level,
                veg_type=item.dish.veg_type,
                allergens=item.dish.allergens,
            )
            for item in cart.items
        ],
        total=total,
        eta_minutes=eta,
        avoid_allergens=avoid,
        budget=user.budget,
        warnings=warnings,
    )


def assert_sellable(user: User, dish: Dish, avoid: list[str]) -> None:
    """The guardrail. Called on every add, every preview and again as the order is placed."""
    if found := violations(dish, Diet(user.diet), avoid):
        raise DomainError(
            f"{found[0].code}_VIOLATION",
            f"Refused: {'; '.join(v.message for v in found)}. Offer a different dish.",
            dish_id=dish.id,
            reasons=[v.message for v in found],
        )
    if problems := availability_problems(dish.restaurant, user):
        code = "RESTAURANT_CLOSED" if not dish.restaurant.is_open else "OUT_OF_DELIVERY_AREA"
        raise DomainError(code, f"Refused: {'; '.join(problems)}.", restaurant_id=dish.restaurant_id)


def edit_cart(
    session: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    *,
    mode: EditMode = "add",
    replace_cart: bool = False,
    avoid_allergens: list[str] | None = None,
) -> CartView:
    """Add a dish, or with mode="set" fix its exact quantity (0 removes it)."""
    cart = load_cart(session, user, lock=True)
    dish = session.scalars(
        select(Dish).where(Dish.id == dish_id.strip().upper()).options(joinedload(Dish.restaurant))
    ).one_or_none()
    if dish is None:
        raise DomainError("DISH_NOT_FOUND", f"No dish has the id {dish_id!r}.", status=404)

    existing = next((i for i in cart.items if i.dish_id == dish.id), None)
    target = quantity if mode == "set" else quantity + (existing.quantity if existing else 0)
    if quantity < 0 or (mode == "add" and quantity == 0):
        raise DomainError("INVALID_QUANTITY", "Quantity must be at least 1 (or 0 with mode 'set').", status=422)
    if target > MAX_QUANTITY:
        raise DomainError("INVALID_QUANTITY", f"At most {MAX_QUANTITY} of one dish per order.", status=422)

    if target == 0:
        if existing is None:
            raise DomainError("NOT_IN_CART", f"{dish.name} is not in the cart.", status=404)
        cart.items.remove(existing)
        if not cart.items:
            cart.avoid_allergens = []
    else:
        starting_over = replace_cart and any(i.dish.restaurant_id != dish.restaurant_id for i in cart.items)
        kept = [] if starting_over else list(cart.items)
        avoid = sorted({*avoid_for(user, cart), *(avoid_allergens or [])})
        assert_sellable(user, dish, avoid)
        # A new allergen mid-order must also hold for what is already in the cart.
        for item in kept:
            assert_sellable(user, item.dish, avoid)
        if kept and kept[0].dish.restaurant_id != dish.restaurant_id:
            current = kept[0].dish.restaurant
            raise DomainError(
                "DIFFERENT_RESTAURANT",
                f"The cart has dishes from {current.name}. One order covers one restaurant. "
                "Ask the user, then retry with replace_cart=true to start over.",
                current_restaurant_id=current.id,
            )
        if starting_over:
            cart.items.clear()
            session.flush()
            existing = None
        cart.avoid_allergens = sorted(set(avoid) - set(user.allergens))
        if existing:
            existing.quantity = target
        else:
            cart.items.append(CartItem(dish_id=dish.id, dish=dish, quantity=target))

    cart.version += 1
    session.flush()
    return cart_view(user, cart)


def clear_cart(session: Session, cart: Cart) -> None:
    cart.items.clear()
    cart.avoid_allergens = []
    cart.version += 1
    session.flush()
