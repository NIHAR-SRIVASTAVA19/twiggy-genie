"""Password hashing, signed bearer tokens and login throttling."""

import time
from collections import defaultdict, deque
from datetime import timedelta
from threading import Lock
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.domain.errors import DomainError
from app.models import User

_ALGORITHM = "HS256"
_hasher = PasswordHasher()
# Verified when the email is unknown, so response time does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash("no-such-user")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def issue_token(user: User, lifetime: timedelta, *, for_genie: bool = False) -> str:
    now = utcnow()
    claims = {"sub": user.id, "ver": user.token_version, "iat": now, "exp": now + lifetime, "genie": for_genie}
    return jwt.encode(claims, get_settings().jwt_secret.get_secret_value(), algorithm=_ALGORITHM)


def _claims(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.InvalidTokenError:
        return None


def is_genie_token(token: str) -> bool:
    """Whether Twiggy's own agent is calling, rather than an assistant the user connected."""
    return bool((_claims(token) or {}).get("genie"))


def user_from_token(session: Session, token: str) -> User | None:
    """The token's owner, or None if it is forged, expired or revoked."""
    claims = _claims(token)
    if claims is None:
        return None
    user = session.get(User, claims["sub"])
    return user if user is not None and user.token_version == claims.get("ver") else None


class RateLimiter:
    """Sliding window held in memory. Enough for one instance; use a shared store to scale out."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                raise DomainError("RATE_LIMITED", "Too many attempts. Wait a minute and try again.", status=429)
            hits.append(now)
