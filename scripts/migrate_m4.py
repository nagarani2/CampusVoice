"""Milestone 4 database upgrade: section targets and acknowledgements.

It adds two tables and one index. It first makes a backup copy. It never
changes or deletes existing rows. Safe to run more than once.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from sqlalchemy import Engine, inspect
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.models import Circular, CircularAcknowledgement, CircularSection
from app.schema_check import missing_milestone_4_parts
from scripts.migrate_m3 import MILESTONE_2_TABLES, backup_database

MILESTONE_3_TABLES = MILESTONE_2_TABLES | {Circular.__tablename__}


def count_rows(database: Path) -> dict[str, int]:
    """Count the rows of every table, to show that nothing was lost."""
    with closing(sqlite3.connect(database)) as connection:
        names = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return {
            name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for (name,) in names
        }


def migrate(target_engine: Engine) -> Path | None:
    """Add what is missing. Return the backup path, or None if nothing was."""
    database = Path(target_engine.url.database or "")
    # Check first: connecting to a missing file would create an empty database.
    if not database.is_file():
        raise ValueError(f"Database not found: {database}")

    tables = set(inspect(target_engine).get_table_names())
    if not MILESTONE_3_TABLES <= tables:
        raise ValueError(
            "This is not a complete Milestone 3 database. "
            "Upgrading from Milestone 2? First run: python -m scripts.migrate_m3"
        )
    if not missing_milestone_4_parts(target_engine):
        return None

    backup = backup_database(database, "m4")
    # "checkfirst" skips anything that already exists, so a run that was
    # interrupted can simply be repeated. The index must come first.
    for index in Circular.__table__.indexes:
        index.create(target_engine, checkfirst=True)
    CircularSection.__table__.create(target_engine, checkfirst=True)
    CircularAcknowledgement.__table__.create(target_engine, checkfirst=True)

    before, after = count_rows(backup), count_rows(database)
    changed = [name for name, rows in before.items() if after.get(name) != rows]
    if changed:
        raise ValueError(
            f"Row counts changed in: {', '.join(changed)}. Was the app still "
            f"running? Your backup is: {backup}"
        )
    return backup


def main() -> None:
    try:
        backup = migrate(engine)
        counts = count_rows(Path(engine.url.database))
    except (ValueError, OSError, sqlite3.Error, SQLAlchemyError) as error:
        raise SystemExit(f"Migration stopped: {error}")
    if backup is None:
        print("The database is already up to date. Nothing was changed.")
    else:
        print(f"Backup saved: {backup}")
        print("Added section targets and acknowledgements. Existing rows were kept.")
    for name, rows in counts.items():
        print(f"  {name}: {rows}")


if __name__ == "__main__":
    main()
