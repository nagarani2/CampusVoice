"""Database connection setup for CampusVoice."""

import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# The project root is the folder that contains "app" and "scripts".
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# Use the DATABASE_URL environment variable if set, otherwise a local file.
DEFAULT_DATABASE_URL = f"sqlite:///{(DATA_DIR / 'campusvoice.db').as_posix()}"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)

# check_same_thread=False lets FastAPI use SQLite from different threads later.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def enable_foreign_keys(dbapi_connection, connection_record):
    """SQLite ignores foreign keys unless we switch them on."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Calling SessionLocal() gives us a new database session.
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    """Parent class for all database models."""
