"""Milestone 3 database upgrade: add the "circulars" table.

It first makes a backup copy. It does not change or delete existing tables.
Safe to run more than once.
"""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import Engine, inspect
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.models import Circular

MILESTONE_2_TABLES = {"colleges", "sections", "users", "students", "faculty_sections"}


def backup_database(database: Path, label: str = "m3") -> Path:
    """Copy the database using SQLite's own safe backup feature."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup = database.with_name(f"{database.stem}.before-{label}-{stamp}.db")
    with closing(sqlite3.connect(database)) as source:
        with closing(sqlite3.connect(backup)) as target:
            source.backup(target)
    return backup


def migrate(target_engine: Engine) -> Path | None:
    """Add the table. Return the backup path, or None if nothing was needed."""
    database = Path(target_engine.url.database or "")
    # Check first: connecting to a missing file would create an empty database.
    if not database.is_file():
        raise ValueError(f"Database not found: {database}")

    tables = set(inspect(target_engine).get_table_names())
    if not MILESTONE_2_TABLES <= tables:
        raise ValueError("This is not a complete Milestone 2 database.")
    if Circular.__tablename__ in tables:
        return None

    backup = backup_database(database)
    Circular.__table__.create(target_engine)
    return backup


def main() -> None:
    try:
        backup = migrate(engine)
    except (ValueError, OSError, sqlite3.Error, SQLAlchemyError) as error:
        raise SystemExit(f"Migration stopped: {error}")
    if backup is None:
        print("The circulars table already exists. Nothing was changed.")
        return
    print(f"Backup saved: {backup}")
    print("Added the circulars table. Existing tables were not changed.")


if __name__ == "__main__":
    main()
