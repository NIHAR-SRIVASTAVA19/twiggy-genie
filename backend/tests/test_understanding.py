import pytest

from app.agent.understanding import is_plain_yes, stated_allergens, stated_limit


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "Yes!",
        "yes please",
        "ok go ahead",
        "Confirm",
        "haan kar do",
        "place the order",
        "yes, order it",
        "हाँ",
        "जी हाँ, कर दो",
        "ठीक है",
    ],
)
def test_plain_yes(text: str) -> None:
    assert is_plain_yes(text)


@pytest.mark.parametrize(
    "text",
    [
        "no",
        "yes but make it two",
        "yes?",
        "not yet",
        "ok what about dessert",
        "don't place it",
        "please",
        "",
        "yes and add a dosa",
        "make it two",
        "yesterday's order",
        "nahi",
        "ok cancel",
        "हाँ लेकिन दो",
        "is it good",
    ],
)
def test_anything_qualified_is_not_a_yes(text: str) -> None:
    assert not is_plain_yes(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("something spicy, no peanuts, I am vegetarian", ["peanut"]),
        ("chinese food, I am allergic to soy", ["soy"]),
        ("allergic to nuts and milk", ["dairy", "peanut", "tree_nut"]),
        ("jain food, gluten free", ["gluten"]),
        ("a dinner without dairy or eggs", ["dairy", "egg"]),
        ("I can't have shellfish", ["shellfish"]),
        ("egg fried rice please", []),
        ("no paneer please", []),
        ("no problem, milk is fine", []),
    ],
)
def test_allergens_stated_in_chat(text: str, expected: list[str]) -> None:
    assert stated_allergens([text]) == expected


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        (["order something spicy under 300 that arrives in 30 minutes"], 300),
        (["a dessert below ₹150"], 150),
        (["dinner for four, budget is Rs. 1,500"], 1500),
        (["kuch teekha 250 ke andar"], 250),
        (["200 rupaye tak kuch bhi"], 200),
        (["something within 30 minutes"], None),
        (["under 300 each please"], None),
        (["two dosas"], None),
        (["under 300", "ok, up to 450 is fine"], 450),
        (["under 300", "forget the budget"], None),
    ],
)
def test_spending_limits_stated_in_chat(messages: list[str], expected: int | None) -> None:
    assert stated_limit(messages) == expected
