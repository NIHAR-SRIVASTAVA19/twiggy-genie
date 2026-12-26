"""Creating users and editing profiles."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.domain.geo import CITY_CENTRE, locate, normalise_city
from app.domain.policy import normalise_allergens, normalise_diet
from app.models import Cart, User
from app.schemas import ProfileView
from app.security import hash_password, verify_password


def create_user(
    session: Session,
    *,
    name: str,
    city: str,
    diet: str,
    allergens: list[str],
    budget: int | None,
    locality: str = CITY_CENTRE,
    address_line: str = "Address not set",
    email: str | None = None,
    password: str | None = None,
) -> User:
    city = normalise_city(city)
    locate(city, locality)
    email = email.strip().lower() if email else None
    if email and session.scalar(select(User.id).where(User.email == email)):
        raise DomainError("EMAIL_TAKEN", "An account with this email already exists. Log in instead.")
    user = User(
        name=name,
        email=email,
        password_hash=hash_password(password) if password else None,
        city=city,
        locality=locality,
        address_line=address_line,
        diet=normalise_diet(diet),
        allergens=normalise_allergens(allergens),
        budget=budget,
        cart=Cart(),
    )
    session.add(user)
    session.flush()
    return user


def authenticate(session: Session, email: str, password: str) -> User:
    user = session.scalars(select(User).where(User.email == email.strip().lower())).one_or_none()
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise DomainError("BAD_CREDENTIALS", "Wrong email or password.", status=401)
    return user


def update_profile(session: Session, user: User, changes: dict[str, Any]) -> User:
    if "city" in changes:
        changes["city"] = normalise_city(changes["city"])
        # A locality belongs to its city, so moving city without naming one resets it.
        changes.setdefault("locality", CITY_CENTRE)
    if "diet" in changes:
        changes["diet"] = normalise_diet(changes["diet"])
    if "allergens" in changes:
        changes["allergens"] = normalise_allergens(changes["allergens"])
    locate(changes.get("city", user.city), changes.get("locality", user.locality))
    for field, value in changes.items():
        setattr(user, field, value)
    session.flush()
    return user


def profile_view(user: User) -> ProfileView:
    return ProfileView(
        user_id=user.id,
        name=user.name,
        email=user.email,
        city=user.city,
        locality=user.locality,
        address_line=user.address_line,
        diet=user.diet,
        allergens=user.allergens,
        budget=user.budget,
    )
