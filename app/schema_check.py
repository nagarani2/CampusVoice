"""Checks whether the database has been upgraded for Milestone 4."""

from sqlalchemy import Connection, Engine, inspect

from app.models import Circular, CircularAcknowledgement, CircularSection

UPGRADE_MESSAGE = "Database upgrade needed. Run: python -m scripts.migrate_m4"


def missing_milestone_4_parts(bind: Engine | Connection) -> list[str]:
    """Names of the Milestone 4 tables and indexes that do not exist yet."""
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    missing = []
    if Circular.__tablename__ in tables:
        existing = {
            index["name"] for index in inspector.get_indexes(Circular.__tablename__)
        }
    else:
        existing = set()
    missing += [
        index.name for index in Circular.__table__.indexes if index.name not in existing
    ]
    missing += [
        model.__tablename__
        for model in (CircularSection, CircularAcknowledgement)
        if model.__tablename__ not in tables
    ]
    return sorted(missing)
