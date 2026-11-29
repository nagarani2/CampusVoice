"""Tests the upgrade of a Milestone 2 database, using temporary files."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.database import Base
from app.models import Circular
from scripts.migrate_m3 import migrate


class MigrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.engine = create_engine(f"sqlite:///{self.path.as_posix()}")
        # Runs first, so Windows can delete the folder afterwards.
        self.addCleanup(self.engine.dispose)

    def make_milestone_2_database(self):
        # Leave out the tables added in Milestones 3 and 4.
        old = [
            t
            for t in Base.metadata.sorted_tables
            if not t.name.startswith("circular")
        ]
        Base.metadata.create_all(self.engine, tables=old)
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO colleges (name, code) VALUES ('Old College', 'OLD')"
            )

    def test_adds_table_keeps_data_and_makes_backup(self):
        self.make_milestone_2_database()
        backup = migrate(self.engine)

        self.assertIn("circulars", inspect(self.engine).get_table_names())
        for path in (self.path, backup):
            with closing(sqlite3.connect(path)) as connection:
                rows = connection.execute("SELECT code FROM colleges").fetchall()
                self.assertEqual(rows, [("OLD",)])
        with closing(sqlite3.connect(backup)) as connection:
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'circulars'"
            ).fetchall()
            self.assertEqual(tables, [])

    def test_second_run_changes_nothing(self):
        self.make_milestone_2_database()
        migrate(self.engine)
        self.assertIsNone(migrate(self.engine))
        self.assertEqual(len(list(self.path.parent.glob("*.db"))), 2)

    def test_missing_database_is_not_created(self):
        with self.assertRaisesRegex(ValueError, "not found"):
            migrate(self.engine)
        self.assertFalse(self.path.exists())

    def test_unrelated_database_is_refused(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("CREATE TABLE something (id INTEGER)")
        with self.assertRaisesRegex(ValueError, "Milestone 2"):
            migrate(self.engine)
        self.assertNotIn(Circular.__tablename__,
                         inspect(self.engine).get_table_names())


if __name__ == "__main__":
    unittest.main()
