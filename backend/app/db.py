"""Engine, session handling and the timezone-safe datetime column type."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, event
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.config import get_settings


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator[datetime]):
    """Always hands back aware UTC datetimes, including on SQLite, which drops the zone."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def utcnow() -> datetime:
    return datetime.now(UTC)


def build_engine(url: str) -> Engine:
    if not url.startswith("sqlite"):
        # No server-side prepared statements: they can break behind a transaction pooler such as Neon's.
        return create_engine(
            url, pool_pre_ping=True, pool_size=10, max_overflow=10, connect_args={"prepare_threshold": None}
        )

    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    # Take the write lock up front so concurrent orders queue instead of failing half way.
    @event.listens_for(engine, "connect")
    def _on_connect(connection: Any, _record: Any) -> None:
        connection.isolation_level = None
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")

    @event.listens_for(engine, "begin")
    def _on_begin(connection: Any) -> None:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


@lru_cache
def get_engine() -> Engine:
    return build_engine(get_settings().sqlalchemy_url)


@contextmanager
def session_scope() -> Iterator[Session]:
    """One transaction: commits on success, rolls back on any exception."""
    factory = sessionmaker(get_engine(), expire_on_commit=False)
    with factory() as session, session.begin():
        yield session


def get_session() -> Iterator[Session]:
    """FastAPI dependency wrapping `session_scope`."""
    with session_scope() as session:
        yield session
