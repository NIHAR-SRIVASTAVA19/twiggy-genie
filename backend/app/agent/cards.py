"""Picks the dishes from a search that the web app shows as cards."""

from itertools import chain, zip_longest
from typing import Any

MAX_CARDS = 6
DISH_FIELDS = ("dish_id", "name", "price", "veg_type", "spice_level", "allergens", "rating", "eta_minutes")


def dish_cards(search: dict[str, Any]) -> dict[str, Any] | None:
    """Best dish of each restaurant first, then second best, so the choice spans restaurants."""
    places = search["restaurants"] or search["alternatives"]
    columns = [
        [
            {**{f: dish[f] for f in DISH_FIELDS}, "restaurant_id": p["restaurant_id"], "restaurant_name": p["name"]}
            for dish in p["dishes"]
        ]
        for p in places
    ]
    dishes = [dish for dish in chain.from_iterable(zip_longest(*columns)) if dish][:MAX_CARDS]
    if not dishes:
        return None
    return {
        "exact": bool(search["restaurants"]),
        "avoid_allergens": search["applied_avoid_allergens"],
        "dishes": dishes,
    }
