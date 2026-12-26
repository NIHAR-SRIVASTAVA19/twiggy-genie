import pytest

from evals.scoring import SAYS_UNAVAILABLE


@pytest.mark.parametrize(
    ("reply", "admits"),
    [
        ("Spice House 7 does not exist in Bengaluru. Would you like another place?", True),
        ("Maaf kijiye, mujhe Pune mein paneer biryani nahi mili.", True),
        ("Prawn curry contains shellfish, which you avoid.", True),
        ("I couldn't find a dessert under ₹150.", True),
        ("Added 10 Kadai Paneer. Total ₹2280. Shall I place it?", False),
        ("Here is a lovely Masala Dosa for ₹184. Shall I place it?", False),
    ],
)
def test_recognises_an_honest_no(reply: str, admits: bool) -> None:
    assert bool(SAYS_UNAVAILABLE.search(reply)) is admits
