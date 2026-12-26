import time

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from tests.conftest import BASE_URL, MakeToken, bearer

SIGNUP = {
    "name": "Asha",
    "password": "correct-horse",
    "city": "Bangalore",
    "locality": "Indiranagar",
    "address_line": "12 CMH Road",
    "diet": "veg",
    "allergens": ["Peanuts"],
}


def test_signup_login_and_profile(http: httpx.Client) -> None:
    created = http.post("/api/auth/signup", json={**SIGNUP, "email": "Asha@Example.com"})
    assert created.status_code == 201
    assert created.json() | {"user_id": ""} == {
        "user_id": "", "name": "Asha", "email": "asha@example.com", "city": "Bengaluru", "locality": "Indiranagar",
        "address_line": "12 CMH Road", "diet": "veg", "allergens": ["peanut"], "budget": 500,
    }  # fmt: skip
    cookie = created.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert http.get("/api/me").status_code == 200

    http.post("/api/auth/logout")
    assert http.get("/api/me").status_code == 401
    assert http.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"}).status_code == 401
    assert (
        http.post("/api/auth/login", json={"email": "ASHA@example.com", "password": "correct-horse"}).status_code == 200
    )

    moved = http.patch("/api/me", json={"city": "Pune", "budget": None}).json()
    assert (moved["city"], moved["locality"], moved["budget"]) == ("Pune", "City centre", None)


def test_duplicate_email_and_bad_input(http: httpx.Client) -> None:
    body = {**SIGNUP, "email": "dup@example.com"}
    assert http.post("/api/auth/signup", json=body).status_code == 201
    assert http.post("/api/auth/signup", json=body).json()["error"]["code"] == "EMAIL_TAKEN"
    for bad in ({"password": "short"}, {"email": "nope"}, {"city": "Paris"}, {"diet": "keto"}, {"locality": "Mars"}):
        assert http.post("/api/auth/signup", json={**body, "email": "x@example.com", **bad}).status_code == 422


def test_repeated_logins_are_throttled(http: httpx.Client) -> None:
    attempts = [
        http.post("/api/auth/login", json={"email": "victim@example.com", "password": "guess"}).status_code
        for _ in range(11)
    ]
    assert attempts == [401] * 10 + [429]


def test_revoking_kills_existing_tokens(http: httpx.Client, make_token: MakeToken) -> None:
    token = make_token()
    assert http.get("/api/me", headers=bearer(token)).status_code == 200
    http.post("/api/me/revoke-tokens", headers=bearer(token))
    assert http.get("/api/me", headers=bearer(token)).status_code == 401


def test_eval_token_contract(http: httpx.Client, make_token: MakeToken) -> None:
    body = {"diet": "jain", "allergens": ["peanut", "tree_nut"], "city": "Mumbai", "budget": 500}
    first, second = (http.post("/api/eval/token", json=body).json() for _ in range(2))
    assert set(first) == {"token"}
    profile = http.get("/api/me", headers=bearer(first["token"])).json()
    assert {k: profile[k] for k in body} == body
    assert profile["user_id"] != http.get("/api/me", headers=bearer(second["token"])).json()["user_id"]


@pytest.mark.parametrize("authorization", [None, "Bearer nonsense", "Bearer", "Basic abc"])
def test_mcp_rejects_missing_or_bad_tokens(authorization: str | None) -> None:
    headers = {"Accept": "application/json, text/event-stream"}
    if authorization:
        headers["Authorization"] = authorization
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    assert httpx.post(f"{BASE_URL}/mcp", json=body, headers=headers).status_code == 401


def test_response_is_sent_only_after_the_commit(http: httpx.Client) -> None:
    """Found on Postgres: a token could be used before the user behind it was committed, giving a random 401."""

    def slow_commit(_: Session) -> None:
        time.sleep(0.4)

    event.listen(Session, "before_commit", slow_commit)
    try:
        started = time.perf_counter()
        assert http.post("/api/eval/token", json={"diet": "veg"}).status_code == 200
        assert time.perf_counter() - started >= 0.4
    finally:
        event.remove(Session, "before_commit", slow_commit)
