"""Add M7 circular source pages and student question history, preserving data."""
import sqlite3
from pathlib import Path

from sqlalchemy import Engine, inspect
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.models import CircularSourcePage, StudentQuestion
from scripts.migrate_m3 import backup_database
from scripts.migrate_m4 import count_rows
from scripts.migrate_m5 import MILESTONE_3_TABLES


def migrate(target_engine: Engine) -> Path | None:
    database = Path(target_engine.url.database or "")
    if not database.is_file():
        raise ValueError(f"Database not found: {database}")
    tables = set(inspect(target_engine).get_table_names())
    required = MILESTONE_3_TABLES | {
        "circular_sections", "circular_acknowledgements",
        "whatsapp_registrations", "whatsapp_notifications", "circular_reminders",
    }
    if not required <= tables:
        raise ValueError("Complete Milestone 6 database required; run migrate_m6 first.")
    new_tables = {CircularSourcePage.__tablename__, StudentQuestion.__tablename__}
    if new_tables <= tables:
        return None
    backup = backup_database(database, "m7")
    CircularSourcePage.__table__.create(target_engine, checkfirst=True)
    StudentQuestion.__table__.create(target_engine, checkfirst=True)
    before, after = count_rows(backup), count_rows(database)
    changed = [name for name, rows in before.items() if after.get(name) != rows]
    if changed:
        raise ValueError(f"Existing row counts changed: {', '.join(changed)}; backup: {backup}")
    return backup


def main() -> None:
    try:
        backup = migrate(engine)
    except (ValueError, OSError, sqlite3.Error, SQLAlchemyError) as error:
        raise SystemExit(f"Migration stopped: {error}")
    print("Already current." if backup is None else f"Backup saved: {backup}\nAdded circular source and student question tables; existing rows were preserved.")


if __name__ == "__main__":
    main()
