"""Request dependencies: the database session and the logged-in user."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.domain.errors import DomainError
from app.models import User
from app.security import user_from_token

SESSION_COOKIE = "twiggy_session"

# scope="function" commits before the response is sent. By default FastAPI commits afterwards, and a client that
# used its new token straight away could be told the user does not exist.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]


def request_token(request: Request) -> str:
    """Bearer header for API clients, HttpOnly cookie for the web app."""
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credential:
        return credential.strip()
    return request.cookies.get(SESSION_COOKIE, "")


TokenDep = Annotated[str, Depends(request_token)]


def current_user(session: SessionDep, token: TokenDep) -> User:
    user = user_from_token(session, token)
    if user is None:
        raise DomainError("NOT_AUTHENTICATED", "Log in to continue.", status=401)
    return user


UserDep = Annotated[User, Depends(current_user)]
