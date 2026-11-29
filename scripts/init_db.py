"""Create the database tables. Safe to run more than once."""

from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app import models  # noqa: F401  (importing registers the tables)
from app.database import Base, engine


def main() -> None:
    try:
        # An older database must be upgraded by the migration scripts, which
        # make a backup first.
        existing = set(inspect(engine).get_table_names())
        if existing and not set(Base.metadata.tables) <= existing:
            raise SystemExit(
                "This database is from an earlier milestone. "
                "Run: python -m scripts.migrate_m4\nNothing was changed."
            )
        Base.metadata.create_all(engine)
    except SQLAlchemyError as error:
        raise SystemExit(f"Could not create the database: {error}")
    print("Database is ready.")
    print("Tables:", ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
