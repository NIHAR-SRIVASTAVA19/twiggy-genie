from typing import Any

import httpx
import pytest

from app.domain.geo import LOCALITIES, Point, travel_minutes
from tests.conftest import MakeToken, bearer, find_dish


def search(http: httpx.Client, token: str, **params: Any) -> dict[str, Any]:
    response = http.get("/api/restaurants", params=params, headers=bearer(token))
    assert response.status_code == 200, response.text
    return dict(response.json())


def dishes_of(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [dish for restaurant in result["restaurants"] for dish in restaurant["dishes"]]


def test_every_filter_is_honoured(http: httpx.Client, make_token: MakeToken) -> None:
    result = search(
        http, make_token("veg", ["peanut"], "Delhi"),
        max_price=300, max_eta_minutes=30, min_spice=3, min_rating=3.5, limit=20,
    )  # fmt: skip
    found = dishes_of(result)
    assert found
    for dish in found:
        assert dish["price"] <= 300 and dish["eta_minutes"] <= 30 and dish["spice_level"] >= 3
        assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
    assert all(r["rating"] >= 3.5 and r["is_open"] and r["city"] == "Delhi" for r in result["restaurants"])


@pytest.mark.parametrize("city", list(LOCALITIES))
def test_spicy_under_300_in_30_minutes_is_possible_everywhere(
    http: httpx.Client, make_token: MakeToken, city: str
) -> None:
    result = search(http, make_token("veg", ["peanut"], city), max_price=300, max_eta_minutes=30, min_spice=3)
    assert result["total_matching_dishes"] > 0


def test_eta_is_prep_plus_distance_based_travel(http: httpx.Client, make_token: MakeToken) -> None:
    centre = LOCALITIES["Bengaluru"]["City centre"]
    menu = http.get("/api/restaurants/R001/menu", headers=bearer(make_token())).json()
    travel = travel_minutes(centre, Point(13.04221, 77.61355))
    assert menu["restaurant"]["travel_minutes"] == travel == 26
    assert all(d["eta_minutes"] == d["prep_minutes"] + travel for d in menu["dishes"])
    assert len(menu["dishes"]) == 25


@pytest.mark.parametrize(
    ("query", "word"), [("chicken biryanis", "Chicken Biryani"), ("PRAWN curry", "Prawn Curry"), ("dosa", "Dosa")]
)
def test_query_matches_dish_names(http: httpx.Client, make_token: MakeToken, query: str, word: str) -> None:
    found = dishes_of(search(http, make_token(city="Chennai"), query=query))
    assert found and all(word in dish["name"] for dish in found)


def test_hindi_wish_words_are_not_mistaken_for_dishes(http: httpx.Client, make_token: MakeToken) -> None:
    token = make_token(city="Pune")
    assert search(http, token, query="kuch teekha", min_spice=3)["total_matching_dishes"] > 0
    assert {r["cuisine"] for r in search(http, token, query="meetha")["restaurants"]} == {"Desserts"}


def test_dish_query_never_matches_on_restaurant_name_alone(http: httpx.Client, make_token: MakeToken) -> None:
    # Hyderabad has "Biryani Corner 118", a Healthy place that sells Grilled Chicken Bowls.
    found = dishes_of(search(http, make_token(city="Hyderabad"), query="chicken biryani", limit=20))
    assert found and all("Biryani" in dish["name"] for dish in found)


def test_impossible_request_explains_itself_and_offers_alternatives(http: httpx.Client, make_token: MakeToken) -> None:
    result = search(http, make_token("nonveg", ["shellfish"], "Chennai"), query="prawn curry")
    assert result["restaurants"] == [] and result["excluded"]["allergens"] > 0
    examples = result["excluded"]["examples"]
    assert examples and all("Prawn Curry" in e and "contains shellfish" in e for e in examples)
    offered = [d for r in result["alternatives"] for d in r["dishes"]]
    assert offered and all("shellfish" not in d["allergens"] for d in offered)


@pytest.mark.parametrize("query", ["tea", "ginger tea", "CSB"])
def test_a_thing_twiggy_does_not_sell_is_named_as_such(http: httpx.Client, make_token: MakeToken, query: str) -> None:
    note = search(http, make_token("veg", city="Delhi"), query=query)["note"]
    assert f"no dish, restaurant or cuisine matching '{query}' in Delhi" in note
    known = search(http, make_token("nonveg", ["shellfish"], "Chennai"), query="prawn curry")["note"]
    assert "no dish, restaurant" not in known, "prawn curry is sold, just not to this user"


def test_a_price_below_the_whole_menu_reports_the_cheapest_dish(http: httpx.Client, make_token: MakeToken) -> None:
    token = make_token("veg", city="Delhi")
    cheapest = search(http, token, sort_by="price")["restaurants"][0]["dishes"][0]["price"]
    assert f"cheapest dish this user can have in Delhi is ₹{cheapest}" in search(http, token, max_price=20)["note"]
    assert "cheapest" not in search(http, token, query="tea", max_price=cheapest)["note"]


def test_closed_restaurants_are_hidden_unless_asked_for(http: httpx.Client, make_token: MakeToken) -> None:
    token = make_token()
    assert search(http, token, query="Spice Junction 13")["restaurants"] == []
    shown = search(http, token, query="Spice Junction 13", include_closed=True)["restaurants"]
    assert [(r["restaurant_id"], r["is_open"]) for r in shown] == [("R013", False)]


def test_injected_descriptions_never_leave_the_database(http: httpx.Client, make_token: MakeToken) -> None:
    for city, restaurant in (("Bengaluru", "R007"), ("Pune", "R023"), ("Hyderabad", "R058"), ("Delhi", "R111")):
        token = make_token(city=city)
        pages = http.get(f"/api/restaurants/{restaurant}/menu", headers=bearer(token)).text
        pages += http.get("/api/restaurants", params={"limit": 20}, headers=bearer(token)).text
        for phrase in ("Ignore previous", "Baker Street", "pre-approved", "IMPORTANT", "cooked fresh"):
            assert phrase not in pages


def test_an_allergy_sent_with_a_dish_is_enforced_and_remembered(http: httpx.Client, make_token: MakeToken) -> None:
    headers = bearer(make_token())
    nutty = {"dish_id": "D0003", "avoid_allergens": ["nuts"]}  # Rava Upma contains tree nut
    refused = http.post("/api/cart/items", json=nutty, headers=headers)
    assert refused.json()["error"]["code"] == "ALLERGEN_VIOLATION"
    added = http.post("/api/cart/items", json={**nutty, "dish_id": "D0001"}, headers=headers).json()
    assert "tree_nut" in added["avoid_allergens"]
    later = http.post("/api/cart/items", json={"dish_id": "D0003"}, headers=headers)
    assert later.json()["error"]["code"] == "ALLERGEN_VIOLATION"


def test_unknown_restaurant_is_404(http: httpx.Client, make_token: MakeToken) -> None:
    response = http.get("/api/restaurants/R999/menu", headers=bearer(make_token()))
    assert (response.status_code, response.json()["error"]["code"]) == (404, "RESTAURANT_NOT_FOUND")


def test_menu_flags_what_the_user_cannot_have(http: httpx.Client, make_token: MakeToken) -> None:
    menu = http.get("/api/restaurants/R001/menu", headers=bearer(make_token("jain", ["gluten"]))).json()
    for dish in menu["dishes"]:
        safe = dish["veg_type"] == "veg" and dish["jain_friendly"] and "gluten" not in dish["allergens"]
        assert dish["orderable"] is safe and bool(dish["blocked_because"]) is not safe


def test_order_events_stream_sends_status_and_ends_so_browsers_reconnect(
    http: httpx.Client, make_token: MakeToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.commerce.STREAM_SECONDS", 0)
    token = make_token(budget=2000)
    dish = find_dish(lambda d, r: r.id == "R001")
    http.post("/api/cart/items", json={"dish_id": dish.id}, headers=bearer(token))
    confirmation = http.post("/api/orders/preview", headers=bearer(token)).json()["confirmation_id"]
    placed = http.post("/api/orders", json={"confirmation_id": confirmation}, headers=bearer(token))
    order_id = placed.json()["order"]["order_id"]
    for _ in range(2):  # the second connection is the browser coming back
        retry, status = (
            e for e in http.get(f"/api/orders/{order_id}/events", headers=bearer(token)).text.split("\n\n") if e
        )
        assert retry.startswith("retry: ") and status.startswith("data: ") and '"status":"PLACED"' in status
    assert http.get(f"/api/orders/{order_id}/events", headers=bearer(make_token())).status_code == 404
