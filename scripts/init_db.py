"""Create the database tables. Safe to run more than once."""

from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app import models  # noqa: F401  (importing registers the tables)
from app import database
from app.database import Base

# Keep the historical module attribute used by the CLI tests and scripts.
engine = database.engine


def initialize_database(bind=None) -> None:
    """Create the current schema without bypassing migration protections.

    ``bind`` is optional for isolated tests. The app passes
    ``app.database.engine``, the same engine used by ``SessionLocal``.
    """
    if bind is None:
        bind = engine
    try:
        # An older database must be upgraded by the migration scripts, which
        # make a backup first.
        existing = set(inspect(bind).get_table_names())
        if existing and not set(Base.metadata.tables) <= existing:
            raise SystemExit(
                "This database is from an earlier milestone. "
                "Run: python -m scripts.migrate_m4\nNothing was changed."
            )
        Base.metadata.create_all(bind)
    except SQLAlchemyError as error:
        raise SystemExit(f"Could not create the database: {error}")


def main() -> None:
    initialize_database()
    print("Database is ready.")
    print("Tables:", ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
