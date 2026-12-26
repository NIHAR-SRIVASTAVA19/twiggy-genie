"""Create the schema and load the dataset. Safe to run on every start, from several instances at once."""

import json
import logging
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Dish, Restaurant

logger = logging.getLogger(__name__)
_STARTUP_LOCK = 7_406_519  # arbitrary key: one instance prepares the database while others wait


def prepare_database(session: Session, data_dir: Path) -> None:
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _STARTUP_LOCK})
    Base.metadata.create_all(session.connection())
    if session.scalar(select(func.count()).select_from(Restaurant)):
        return
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    session.add_all(Restaurant(**row) for row in restaurants)
    session.flush()
    session.add_all(Dish(**row) for row in dishes)
    logger.info("Seeded %d restaurants and %d dishes", len(restaurants), len(dishes))
