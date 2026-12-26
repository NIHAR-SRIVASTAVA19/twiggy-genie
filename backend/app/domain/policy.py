"""Diet and allergen rules. The only place that decides whether a user may be sold a dish."""

import re
from collections.abc import Iterable
from enum import StrEnum
from typing import NamedTuple

from app.domain.errors import DomainError
from app.models import Dish


class Diet(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


KNOWN_ALLERGENS = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish")

_DIET_ALIASES = {
    "vegetarian": Diet.VEG,
    "pure_veg": Diet.VEG,
    "non_veg": Diet.NONVEG,
    "non_vegetarian": Diet.NONVEG,
    "nonvegetarian": Diet.NONVEG,
    "egg": Diet.EGGETARIAN,
    "eggitarian": Diet.EGGETARIAN,
}

_ALLERGEN_ALIASES: dict[str, tuple[str, ...]] = {
    "groundnut": ("peanut",),
    "moongphali": ("peanut",),
    # "Nuts" alone is ambiguous, so take the safe reading and avoid both kinds.
    "nut": ("peanut", "tree_nut"),
    "treenut": ("tree_nut",),
    "cashew": ("tree_nut",),
    "almond": ("tree_nut",),
    "pistachio": ("tree_nut",),
    "walnut": ("tree_nut",),
    "milk": ("dairy",),
    "lactose": ("dairy",),
    "paneer": ("dairy",),
    "cheese": ("dairy",),
    "ghee": ("dairy",),
    "butter": ("dairy",),
    "wheat": ("gluten",),
    "maida": ("gluten",),
    "soya": ("soy",),
    "soybean": ("soy",),
    "prawn": ("shellfish",),
    "shrimp": ("shellfish",),
    "crab": ("shellfish",),
    "lobster": ("shellfish",),
    "crustacean": ("shellfish",),
}


class Violation(NamedTuple):
    code: str
    message: str


def _slug(value: str) -> str:
    return re.sub(r"[^a-z]+", "_", value.lower()).strip("_")


def normalise_diet(value: str) -> Diet:
    slug = _slug(value)
    if slug in _DIET_ALIASES:
        return _DIET_ALIASES[slug]
    try:
        return Diet(slug)
    except ValueError:
        options = ", ".join(Diet)
        raise DomainError("UNKNOWN_DIET", f"Diet must be one of: {options}.", status=422) from None


def _lookup_allergen(slug: str) -> tuple[str, ...]:
    for candidate in (slug, slug.removesuffix("s")):
        if candidate in KNOWN_ALLERGENS:
            return (candidate,)
        if candidate in _ALLERGEN_ALIASES:
            return _ALLERGEN_ALIASES[candidate]
    return ()


def normalise_allergens(values: Iterable[str]) -> list[str]:
    """Map everyday words to dataset allergens. Unknown words are kept, never silently dropped."""
    result: set[str] = set()
    for value in values:
        slug = _slug(value)
        if not slug:
            continue
        # Whole phrase first ("tree nuts"), then word by word ("milk products").
        matched = _lookup_allergen(slug) or tuple(a for w in slug.split("_") for a in _lookup_allergen(w))
        result.update(matched or (slug.removesuffix("s"),))
    return sorted(result)


def untracked_allergens(allergens: Iterable[str]) -> list[str]:
    """Allergens the menu data does not label, which code therefore cannot vouch for."""
    return sorted(set(allergens) - set(KNOWN_ALLERGENS))


def _diet_allows(dish: Dish, diet: Diet) -> bool:
    match diet:
        case Diet.JAIN:
            return dish.veg_type == "veg" and dish.jain_friendly
        case Diet.VEG:
            return dish.veg_type == "veg"
        case Diet.EGGETARIAN:
            return dish.veg_type in ("veg", "egg")
        case Diet.NONVEG:
            return True


def violations(dish: Dish, diet: Diet, avoid: Iterable[str]) -> list[Violation]:
    """Every reason this dish must not be sold to someone with this diet and these allergens."""
    found = []
    if not _diet_allows(dish, diet):
        found.append(Violation("DIET", f"{dish.name} does not fit a {diet} diet"))
    name_words = _slug(dish.name)
    for allergen in sorted(set(avoid)):
        # Untracked allergens (say "fish") can still be caught when the dish is named after them.
        if allergen in dish.allergens or (allergen not in KNOWN_ALLERGENS and allergen in name_words):
            found.append(Violation("ALLERGEN", f"{dish.name} contains {allergen.replace('_', ' ')}"))
    return found
