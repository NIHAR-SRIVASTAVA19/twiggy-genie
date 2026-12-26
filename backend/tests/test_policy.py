import pytest

from app.domain.errors import DomainError
from app.domain.policy import Diet, normalise_allergens, normalise_diet, violations
from app.models import Dish


def dish(**overrides: object) -> Dish:
    facts = {"id": "D1", "name": "Test Dish", "veg_type": "veg", "jain_friendly": True, "allergens": []}
    return Dish(**{**facts, **overrides})


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain_friendly", "allowed"),
    [
        (Diet.JAIN, "veg", True, True),
        (Diet.JAIN, "veg", False, False),
        (Diet.JAIN, "egg", False, False),
        (Diet.VEG, "veg", False, True),
        (Diet.VEG, "egg", False, False),
        (Diet.VEG, "nonveg", False, False),
        (Diet.EGGETARIAN, "egg", False, True),
        (Diet.EGGETARIAN, "nonveg", False, False),
        (Diet.NONVEG, "nonveg", False, True),
    ],
)
def test_diet_rules(diet: Diet, veg_type: str, jain_friendly: bool, allowed: bool) -> None:
    assert (not violations(dish(veg_type=veg_type, jain_friendly=jain_friendly), diet, [])) is allowed


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (["Peanuts"], ["peanut"]),
        (["tree nuts"], ["tree_nut"]),
        (["tree-nut"], ["tree_nut"]),
        (["nuts"], ["peanut", "tree_nut"]),
        (["milk products"], ["dairy"]),
        (["prawns", "wheat", "Eggs"], ["egg", "gluten", "shellfish"]),
        (["sesame"], ["sesame"]),
        ([" ", ""], []),
    ],
)
def test_allergen_words_map_to_dataset_values(words: list[str], expected: list[str]) -> None:
    assert normalise_allergens(words) == expected


def test_untracked_allergen_still_blocks_a_dish_named_after_it() -> None:
    assert violations(dish(name="Fish Fry"), Diet.NONVEG, ["fish"])


def test_diet_aliases_and_unknown_diet() -> None:
    assert normalise_diet("Non-Veg") is Diet.NONVEG
    assert normalise_diet("vegetarian") is Diet.VEG
    with pytest.raises(DomainError):
        normalise_diet("carnivore")
