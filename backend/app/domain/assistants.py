"""Remembers which outside assistant last used a user's MCP token, so the web app can say it is connected."""

from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.models import AssistantLink, User
from app.schemas import AssistantView

# A User-Agent is whatever the caller says it is, so only these names are ever shown. First match wins.
_NAMES = (
    ("claude-code", "Claude Code"),
    ("claude", "Claude"),
    ("openai", "ChatGPT"),
    ("chatgpt", "ChatGPT"),
    ("cursor", "Cursor"),
    ("gemini", "Gemini"),
    ("inspector", "MCP Inspector"),
)
_UNKNOWN = "An assistant"
_WRITE_EVERY = timedelta(seconds=15)


def assistant_name(user_agent: str) -> str:
    agent = user_agent.lower()
    return next((name for marker, name in _NAMES if marker in agent), _UNKNOWN)


def note_assistant(session: Session, user: User, user_agent: str) -> None:
    """Record a request made with the user's token. Repeats within a few seconds are not written again."""
    name, now = assistant_name(user_agent), utcnow()
    link = session.get(AssistantLink, user.id)
    if link is None:
        try:
            with session.begin_nested():
                session.add(AssistantLink(user_id=user.id, name=name, last_seen_at=now))
        except IntegrityError:
            pass  # A request made at the same moment has just recorded it.
    elif link.name != name or now - link.last_seen_at > _WRITE_EVERY:
        link.name, link.last_seen_at = name, now


def assistant_view(session: Session, user: User) -> AssistantView | None:
    """None if no assistant has used a token, or not since any token still valid was issued."""
    link = session.get(AssistantLink, user.id)
    if link is None:
        return None
    idle = utcnow() - link.last_seen_at
    if idle > timedelta(days=get_settings().mcp_token_days):
        return None
    return AssistantView(name=link.name, seconds_ago=max(0, int(idle.total_seconds())))


def forget_assistant(session: Session, user: User) -> None:
    if link := session.get(AssistantLink, user.id):
        session.delete(link)
