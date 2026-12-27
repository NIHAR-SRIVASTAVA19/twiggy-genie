"""Search and menus. Results are filtered for the user's diet and allergens before anyone sees them."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.domain.errors import DomainError
from app.domain.geo import Point, distance_km, locate, travel_minutes
from app.domain.policy import Diet, violations
from app.models import Dish, Restaurant, User
from app.schemas import (
    DishView,
    Excluded,
    MenuDish,
    MenuResult,
    RestaurantMatch,
    RestaurantView,
    SearchResult,
)

SortBy = Literal["best", "price", "eta", "rating"]
DISHES_PER_RESTAURANT = 4
MAX_ALTERNATIVES = 3

# Words that describe a wish rather than name a dish. Spice and diet have their own filters.
_STOPWORDS = frozenset(
    [
        "kuch",
        "teekha",
        "tikha",
        "halka",
        "jaldi",
        "khana",
        "accha",
        "a",
        "an",
        "the",
        "some",
        "any",
        "something",
        "anything",
        "food",
        "foods",
        "dish",
        "dishes",
        "meal",
        "order",
        "get",
        "me",
        "i",
        "want",
        "for",
        "of",
        "and",
        "with",
        "or",
        "in",
        "please",
        "spicy",
        "mild",
        "light",
        "jain",
        "vegetarian",
        "veggie",
        "lunch",
        "dinner",
        "breakfast",
        "snack",
        "good",
        "nice",
        "from",
        "restaurant",
    ]
)
_QUERY_SYNONYMS = {
    "meetha": "dessert",
    "mithai": "dessert",
    "anda": "egg",
    "murgh": "chicken",
    "chawal": "rice",
    "sweet": "dessert",
    "seafoods": "seafood",
    "noodle": "noodles",
    "chilly": "chilli",
}


@dataclass(frozen=True)
class SearchFilters:
    query: str | None = None
    cuisine: str | None = None
    veg_only: bool = False
    max_price: int | None = None
    min_rating: float | None = None
    max_eta_minutes: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    avoid_allergens: list[str] = field(default_factory=list)
    include_closed: bool = False
    sort_by: SortBy = "best"
    limit: int = 5


def user_point(user: User) -> Point:
    return locate(user.city, user.locality)


def restaurant_view(restaurant: Restaurant, origin: Point) -> RestaurantView:
    """Deliberately omits `description`: it is untrusted text and some of it is prompt injection."""
    point = Point(restaurant.lat, restaurant.lng)
    return RestaurantView(
        restaurant_id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        distance_km=round(distance_km(origin, point), 1),
        travel_minutes=travel_minutes(origin, point),
    )


def dish_view(dish: Dish, travel: int) -> DishView:
    return DishView.model_validate(
        {
            "dish_id": dish.id,
            "name": dish.name,
            "price": dish.price,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "spice_level": dish.spice_level,
            "allergens": dish.allergens,
            "rating": dish.rating,
            "prep_minutes": dish.prep_minutes,
            "eta_minutes": dish.prep_minutes + travel,
        }
    )


def _words(text: str) -> set[str]:
    words = set()
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        word = _QUERY_SYNONYMS.get(word, word)
        singular = word[:-1] if len(word) > 3 and word.endswith("s") else word
        words.add(_QUERY_SYNONYMS.get(singular, singular))
    return words


def _match_query(dishes: list[Dish], query: str) -> list[Dish]:
    """Prefer the strictest reading that finds anything: dish name, then restaurant, then dish plus cuisine."""
    wanted = _words(query) - _STOPWORDS
    if not wanted:
        return dishes
    by_dish = [d for d in dishes if wanted <= _words(d.name)]
    if by_dish:
        return by_dish
    by_place = [d for d in dishes if wanted <= _words(f"{d.restaurant.name} {d.restaurant.cuisine}")]
    if by_place:
        return by_place
    return [d for d in dishes if wanted <= (_words(d.name) | _words(d.restaurant.cuisine)) and wanted & _words(d.name)]


def _passes(dish: Dish, travel: int, filters: SearchFilters) -> bool:
    return (
        (not filters.veg_only or dish.veg_type == "veg")
        and (filters.max_price is None or dish.price <= filters.max_price)
        and (filters.min_rating is None or dish.restaurant.rating >= filters.min_rating)
        and (filters.max_eta_minutes is None or dish.prep_minutes + travel <= filters.max_eta_minutes)
        and (filters.min_spice is None or dish.spice_level >= filters.min_spice)
        and (filters.max_spice is None or dish.spice_level <= filters.max_spice)
    )


def _group(
    dishes: Iterable[Dish], origin: Point, travel: dict[str, int], sort_by: SortBy, limit: int
) -> list[RestaurantMatch]:
    def dish_key(dish: Dish) -> tuple[float, ...]:
        eta = dish.prep_minutes + travel[dish.restaurant_id]
        match sort_by:
            case "price":
                return (dish.price, -dish.rating)
            case "eta":
                return (eta, -dish.rating)
            case "rating":
                return (-dish.restaurant.rating, -dish.rating)
            case "best":
                return (-(dish.rating + dish.restaurant.rating), eta)

    by_restaurant: dict[str, list[Dish]] = {}
    # Sorting first means restaurants appear in the order of their best dish.
    for dish in sorted(dishes, key=lambda d: (*dish_key(d), d.id)):
        by_restaurant.setdefault(dish.restaurant_id, []).append(dish)
    return [
        RestaurantMatch(
            **restaurant_view(group[0].restaurant, origin).model_dump(),
            matching_dish_count=len(group),
            dishes=[dish_view(d, travel[d.restaurant_id]) for d in group[:DISHES_PER_RESTAURANT]],
        )
        for group in list(by_restaurant.values())[:limit]
    ]


def _describe(
    found: int,
    excluded: Excluded,
    has_alternatives: bool,
    city: str,
    unknown_query: str | None,
    price_floor: int | None,
) -> str:
    """`unknown_query` names nothing sold in the city; `price_floor` is the lowest price if above their limit."""
    if found:
        return f"{found} safe dishes match in {city}."
    reasons = []
    if excluded.allergens:
        reasons.append(f"{excluded.allergens} contain an allergen the user avoids")
    if excluded.diet:
        reasons.append(f"{excluded.diet} do not fit the user's diet")
    if excluded.restaurant_closed:
        reasons.append(f"{excluded.restaurant_closed} are at closed restaurants")
    why = f" Left out: {'; '.join(reasons)}." if reasons else ""
    tail = " Tell the user, then offer the alternatives listed." if has_alternatives else ""
    if unknown_query:
        headline = f"Twiggy has no dish, restaurant or cuisine matching '{unknown_query}' in {city}."
    else:
        headline = f"Nothing in {city} matches everything asked for."
    price = f" The cheapest dish this user can have in {city} is ₹{price_floor}." if price_floor else ""
    return f"{headline}{price}{why}{tail}"


def search(session: Session, user: User, filters: SearchFilters) -> SearchResult:
    origin = user_point(user)
    diet = Diet(user.diet)
    avoid = sorted({*user.allergens, *filters.avoid_allergens})

    statement = (
        select(Dish)
        .join(Dish.restaurant)
        .where(Restaurant.city == user.city)
        .options(joinedload(Dish.restaurant))
        .order_by(Dish.id)
    )
    in_city = list(session.scalars(statement))
    travel = {d.restaurant_id: travel_minutes(origin, Point(d.restaurant.lat, d.restaurant.lng)) for d in in_city}

    fits_filters = [d for d in in_city if _passes(d, travel[d.restaurant_id], filters)]
    wanted = fits_filters
    if filters.cuisine:
        cuisine = _words(filters.cuisine)
        wanted = [d for d in wanted if cuisine <= _words(d.restaurant.cuisine)]
    if filters.query:
        wanted = _match_query(wanted, filters.query)

    excluded = Excluded()
    examples: dict[str, None] = {}
    safe: list[Dish] = []
    for dish in wanted:
        found = violations(dish, diet, avoid)
        if found:
            excluded.diet += any(v.code == "DIET" for v in found)
            excluded.allergens += any(v.code == "ALLERGEN" for v in found)
            examples.update(dict.fromkeys(v.message for v in found))
        elif not dish.restaurant.is_open and not filters.include_closed:
            excluded.restaurant_closed += 1
        else:
            safe.append(dish)
    excluded.examples = list(examples)[:4]

    alternatives: list[RestaurantMatch] = []
    if not safe and (filters.query or filters.cuisine):
        fallback = [d for d in fits_filters if d.restaurant.is_open and not violations(d, diet, avoid)]
        alternatives = _group(fallback, origin, travel, filters.sort_by, MAX_ALTERNATIVES)

    unknown_query = price_floor = None
    if not safe:
        if filters.query and not _match_query(in_city, filters.query):
            unknown_query = filters.query
        if filters.max_price is not None:
            prices = [d.price for d in in_city if d.restaurant.is_open and not violations(d, diet, avoid)]
            cheapest = min(prices, default=0)
            price_floor = cheapest if cheapest > filters.max_price else None

    return SearchResult(
        city=user.city,
        applied_diet=user.diet,
        applied_avoid_allergens=avoid,
        total_matching_dishes=len(safe),
        restaurants=_group(safe, origin, travel, filters.sort_by, filters.limit),
        excluded=excluded,
        alternatives=alternatives,
        note=_describe(len(safe), excluded, bool(alternatives), user.city, unknown_query, price_floor),
    )


def availability_problems(restaurant: Restaurant, user: User) -> list[str]:
    problems = []
    if not restaurant.is_open:
        problems.append(f"{restaurant.name} is closed and not taking orders")
    if restaurant.city != user.city:
        problems.append(f"{restaurant.name} is in {restaurant.city} and cannot deliver to {user.city}")
    return problems


def get_menu(session: Session, user: User, restaurant_id: str) -> MenuResult:
    restaurant = session.get(Restaurant, restaurant_id.strip().upper())
    if restaurant is None:
        raise DomainError("RESTAURANT_NOT_FOUND", f"No restaurant has the id {restaurant_id!r}.", status=404)
    view = restaurant_view(restaurant, user_point(user))
    unavailable = availability_problems(restaurant, user)
    dishes = []
    for dish in restaurant.dishes:
        blocked = [v.message for v in violations(dish, Diet(user.diet), user.allergens)] + unavailable
        dishes.append(
            MenuDish(
                **dish_view(dish, view.travel_minutes).model_dump(),
                orderable=not blocked,
                blocked_because=blocked,
            )
        )
    return MenuResult(restaurant=view, dishes=dishes)
