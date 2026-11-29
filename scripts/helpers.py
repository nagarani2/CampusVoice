"""Small helper functions shared by the scripts."""

import os
from getpass import getpass

from sqlalchemy import inspect

from app.database import Base, engine
from app.schema_check import missing_milestone_4_parts
from app.security import validate_password


def require_tables() -> None:
    """Stop with a clear message if the database was not initialised."""
    existing = set(inspect(engine).get_table_names())
    if not set(Base.metadata.tables) <= existing or missing_milestone_4_parts(engine):
        raise SystemExit(
            "The database is missing tables. Upgrading? Run: "
            "python -m scripts.migrate_m4 (from Milestone 2, run "
            "python -m scripts.migrate_m3 first)\n"
            "New setup? Run: python -m scripts.init_db"
        )


def get_temporary_password() -> str:
    """Read the password from CAMPUSVOICE_PASSWORD or ask for it."""
    password = os.getenv("CAMPUSVOICE_PASSWORD")
    if password is None:
        print("Choose a temporary password for the new demo accounts.")
        print("Nothing appears on screen while you type. This is normal.")
        password = getpass("Password (at least 8 characters): ")
        if getpass("Type it again: ") != password:
            raise SystemExit("Passwords do not match. Nothing was saved.")
    try:
        validate_password(password)
    except ValueError as error:
        raise SystemExit(f"{error} Nothing was saved.")
    return password
