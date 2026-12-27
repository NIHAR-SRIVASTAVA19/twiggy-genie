"""Sign up, log in, profile and tokens."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import SESSION_COOKIE, SessionDep, UserDep
from app.config import get_settings
from app.domain.accounts import authenticate, create_user, profile_view, update_profile
from app.domain.assistants import assistant_view, forget_assistant
from app.domain.geo import CITY_CENTRE, LOCALITIES
from app.domain.policy import KNOWN_ALLERGENS, Diet
from app.models import User
from app.schemas import AssistantView, ProfileView
from app.security import RateLimiter, issue_token

router = APIRouter(prefix="/api")

_login_limit = RateLimiter(limit=10, window_seconds=60)
_signup_limit = RateLimiter(limit=20, window_seconds=60)
_eval_limit = RateLimiter(limit=300, window_seconds=60)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
AddressLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Budget = Annotated[int, Field(gt=0, le=100_000)]
Allergens = Annotated[list[Annotated[str, StringConstraints(max_length=40)]], Field(max_length=20)]


class SignupBody(BaseModel):
    name: Name
    email: Email
    password: str = Field(min_length=8, max_length=128)
    city: str
    locality: str = CITY_CENTRE
    address_line: AddressLine
    diet: str
    allergens: Allergens = Field(default_factory=list)
    budget: Budget | None = 500


class LoginBody(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class ProfilePatch(BaseModel):
    name: Name | None = None
    city: str | None = None
    locality: str | None = None
    address_line: AddressLine | None = None
    diet: str | None = None
    allergens: Allergens | None = None
    budget: Budget | None = None


class EvalProfile(BaseModel):
    diet: str = Diet.NONVEG
    allergens: Allergens = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: Budget | None = None


class TokenResponse(BaseModel):
    token: str


class OptionsResponse(BaseModel):
    cities: dict[str, list[str]]
    diets: list[str]
    allergens: list[str]


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _start_session(response: Response, user: User) -> None:
    settings = get_settings()
    lifetime = timedelta(hours=settings.session_hours)
    response.set_cookie(
        SESSION_COOKIE,
        issue_token(user, lifetime),
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
    )


@router.get("/options")
def options() -> OptionsResponse:
    return OptionsResponse(
        cities={city: list(places) for city, places in LOCALITIES.items()},
        diets=list(Diet),
        allergens=list(KNOWN_ALLERGENS),
    )


@router.post("/auth/signup", status_code=201)
def signup(body: SignupBody, request: Request, response: Response, session: SessionDep) -> ProfileView:
    _signup_limit.check(_client(request))
    user = create_user(session, **body.model_dump())
    _start_session(response, user)
    return profile_view(user)


@router.post("/auth/login")
def login(body: LoginBody, response: Response, session: SessionDep) -> ProfileView:
    # Keyed by account, not address: a forged X-Forwarded-For header must not reset the count.
    _login_limit.check(body.email.strip().lower())
    user = authenticate(session, body.email, body.password)
    _start_session(response, user)
    return profile_view(user)


@router.post("/auth/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me")
def me(user: UserDep) -> ProfileView:
    return profile_view(user)


@router.patch("/me")
def edit_me(body: ProfilePatch, user: UserDep, session: SessionDep) -> ProfileView:
    changes = body.model_dump(exclude_unset=True)
    # Only the budget may be cleared; a null anywhere else means "leave it alone".
    changes = {key: value for key, value in changes.items() if value is not None or key == "budget"}
    return profile_view(update_profile(session, user, changes))


@router.post("/me/mcp-token")
def create_mcp_token(user: UserDep) -> TokenResponse:
    """A long-lived bearer token for connecting Claude, Cursor or MCP Inspector to this account."""
    return TokenResponse(token=issue_token(user, timedelta(days=get_settings().mcp_token_days)))


@router.get("/me/assistant")
def connected_assistant(user: UserDep, session: SessionDep) -> AssistantView | None:
    """The outside assistant that last used this account over MCP, if any."""
    return assistant_view(session, user)


@router.post("/me/revoke-tokens", status_code=204)
def revoke_tokens(user: UserDep, response: Response, session: SessionDep) -> None:
    """Invalidate every token for this account, including the current browser session."""
    user.token_version += 1
    forget_assistant(session, user)
    response.delete_cookie(SESSION_COOKIE)


@router.post("/eval/token")
def eval_token(body: EvalProfile, request: Request, session: SessionDep) -> TokenResponse:
    """Contract endpoint: a fresh user with this profile, and a bearer token for /mcp and the API."""
    _eval_limit.check(_client(request))
    user = create_user(
        session,
        name="Eval user",
        address_line="1 Test Street",
        diet=body.diet,
        allergens=body.allergens,
        city=body.city,
        budget=body.budget,
    )
    return TokenResponse(token=issue_token(user, timedelta(days=1)))
