"""Additive Milestone 5 migration. Backs up first and preserves existing rows."""
import sqlite3
from pathlib import Path
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import SQLAlchemyError
from app.database import engine
from app.models import WhatsAppNotification, WhatsAppRegistration
from scripts.migrate_m4 import MILESTONE_3_TABLES, count_rows
from scripts.migrate_m3 import backup_database

def migrate(target_engine: Engine) -> Path | None:
    database = Path(target_engine.url.database or "")
    if not database.is_file():
        raise ValueError(f"Database not found: {database}")
    tables = set(inspect(target_engine).get_table_names())
    required = MILESTONE_3_TABLES | {"circular_sections", "circular_acknowledgements"}
    if not required <= tables:
        raise ValueError("Complete Milestone 4 database required; run migrate_m4 first.")
    if {WhatsAppRegistration.__tablename__, WhatsAppNotification.__tablename__} <= tables:
        return None
    backup = backup_database(database, "m5")
    WhatsAppRegistration.__table__.create(target_engine, checkfirst=True)
    WhatsAppNotification.__table__.create(target_engine, checkfirst=True)
    before, after = count_rows(backup), count_rows(database)
    changed = [name for name, rows in before.items() if after.get(name) != rows]
    if changed:
        raise ValueError(f"Existing row counts changed: {', '.join(changed)}; backup: {backup}")
    return backup

def main() -> None:
    try:
        backup = migrate(engine)
        print("Already current." if backup is None else f"Backup saved: {backup}\nAdded WhatsApp simulation tables; existing data preserved.")
    except (ValueError, OSError, sqlite3.Error, SQLAlchemyError) as error:
        raise SystemExit(f"Migration stopped: {error}")

if __name__ == "__main__":
    main()
