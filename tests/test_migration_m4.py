"""Tests the upgrade of a Milestone 3 database, using temporary files."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.circular_services import send_circular_to_sections
from app.database import Base, enable_foreign_keys
from app.inbox_services import acknowledge_circular, list_student_circulars
from app.models import Circular, CircularAcknowledgement, UserRole
from app.schema_check import missing_milestone_4_parts
from scripts import init_db, migrate_m3, migrate_m4
from tests.m3_helpers import TELUGU_SUMMARY

NEW_TABLES = {"circular_sections", "circular_acknowledgements"}
INDEX = "uq_circulars_college_id_id"

# Fictional rows, as a Milestone 3 database would hold them.
OLD_ROWS = [
    "INSERT INTO colleges (id, name, code) VALUES (1, 'Old College', 'OLD')",
    "INSERT INTO sections (id, college_id, name) VALUES (1, 1, 'SEC-1')",
    "INSERT INTO users (id, college_id, full_name, email, password_hash, role, "
    "is_active) VALUES (1, 1, 'Faculty Demo', 'f@example.edu', 'x', 'faculty', 1)",
    "INSERT INTO users (id, college_id, full_name, email, password_hash, role, "
    "is_active) VALUES (2, 1, 'Student Demo', 's@example.edu', 'x', 'student', 1)",
    "INSERT INTO students (id, college_id, user_id, section_id, roll_number) "
    "VALUES (1, 1, 2, 1, 'R001')",
    "INSERT INTO faculty_sections (faculty_user_id, section_id, college_id) "
    "VALUES (1, 1, 1)",
] + [
    "INSERT INTO circulars (id, college_id, faculty_user_id, title, "
    "target_audience, important_dates, student_actions, summary_en, summary_te, "
    "original_filename, file_sha256, extraction_method, status, uploaded_at, "
    f"approved_at) VALUES ({number}, 1, 1, 'Old circular {number}', 'All', '', '', "
    f"'An old summary.', '{TELUGU_SUMMARY}', NULL, NULL, 'manual', 'approved', "
    "'2026-11-28 04:00:00', '2026-11-28 04:05:00')"
    for number in (1, 2)
]


def snapshot(path: Path) -> dict[str, list]:
    """Every row of every table, to compare before and after."""
    with closing(sqlite3.connect(path)) as connection:
        names = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        return {
            name: connection.execute(f'SELECT * FROM "{name}" ORDER BY 1, 2').fetchall()
            for (name,) in names
        }


class MigrationCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.engine = create_engine(f"sqlite:///{self.path.as_posix()}")
        event.listen(self.engine, "connect", enable_foreign_keys)
        # Runs first, so Windows can delete the folder afterwards.
        self.addCleanup(self.engine.dispose)

    def make_old_database(self, rows=OLD_ROWS):
        old = [t for t in Base.metadata.sorted_tables if t.name not in NEW_TABLES]
        Base.metadata.create_all(self.engine, tables=old)
        with self.engine.begin() as connection:
            connection.exec_driver_sql(f"DROP INDEX {INDEX}")
            for statement in rows:
                connection.exec_driver_sql(statement)

    def databases(self):
        return list(self.path.parent.glob("*.db"))

    def student_acknowledges_circular_1(self):
        with Session(self.engine) as session, session.begin():
            faculty = get_current_user(session, 1, 1)
            student = get_current_user(session, 2, 1)
            send_circular_to_sections(session, faculty, 1, [1])
            self.assertTrue(acknowledge_circular(session, student, 1))


class Milestone4MigrationTests(MigrationCase):
    def test_old_database_is_detected(self):
        self.make_old_database()
        self.assertEqual(
            missing_milestone_4_parts(self.engine), sorted(NEW_TABLES | {INDEX})
        )

    def test_keeps_every_row(self):
        self.make_old_database()
        before = snapshot(self.path)
        backup = migrate_m4.migrate(self.engine)

        after = snapshot(self.path)
        self.assertEqual({name: after[name] for name in before}, before)
        self.assertEqual(len(after["circulars"]), 2)
        for name in NEW_TABLES:
            self.assertEqual(after[name], [])
        self.assertEqual(missing_milestone_4_parts(self.engine), [])
        # The backup is the database as it was.
        self.assertEqual(snapshot(backup), before)
        self.assertIn("before-m4", backup.name)

    def test_database_stays_healthy(self):
        self.make_old_database()
        migrate_m4.migrate(self.engine)
        with closing(sqlite3.connect(self.path)) as connection:
            check = connection.execute("PRAGMA integrity_check").fetchall()
            self.assertEqual(check, [("ok",)])
            self.assertEqual(
                connection.execute("PRAGMA foreign_key_check").fetchall(), []
            )

    def test_old_circulars_are_not_sent_automatically(self):
        self.make_old_database()
        migrate_m4.migrate(self.engine)
        with Session(self.engine) as session:
            student = get_current_user(session, 2, 1)
            self.assertEqual(list_student_circulars(session, student), [])

    def test_upgraded_database_accepts_targets_and_acknowledgements(self):
        self.make_old_database()
        migrate_m4.migrate(self.engine)
        self.student_acknowledges_circular_1()
        with Session(self.engine) as session:
            student = get_current_user(session, 2, 1)
            self.assertEqual(student.role, UserRole.STUDENT)
            self.assertTrue(
                list_student_circulars(session, student)[0]["acknowledged_at"]
            )

    def test_running_again_keeps_acknowledgements(self):
        self.make_old_database()
        migrate_m4.migrate(self.engine)
        self.student_acknowledges_circular_1()
        before = snapshot(self.path)

        self.assertIsNone(migrate_m4.migrate(self.engine))
        self.assertEqual(snapshot(self.path), before)
        self.assertEqual(len(self.databases()), 2)  # No second backup.

    def test_finishes_an_interrupted_run(self):
        self.make_old_database()
        migrate_m4.migrate(self.engine)
        # Pretend the last step never happened.
        CircularAcknowledgement.__table__.drop(self.engine)

        self.assertIsNotNone(migrate_m4.migrate(self.engine))
        self.assertEqual(missing_milestone_4_parts(self.engine), [])
        self.assertEqual(len(snapshot(self.path)["circulars"]), 2)

    def test_adds_a_missing_index_and_keeps_acknowledgements(self):
        self.make_old_database()
        migrate_m4.migrate(self.engine)
        self.student_acknowledges_circular_1()
        before = snapshot(self.path)
        with self.engine.begin() as connection:
            connection.exec_driver_sql(f"DROP INDEX {INDEX}")

        self.assertIsNotNone(migrate_m4.migrate(self.engine))
        self.assertEqual(snapshot(self.path), before)
        self.assertEqual(missing_milestone_4_parts(self.engine), [])

    def test_milestone_2_database_upgrades_in_two_steps(self):
        self.make_old_database(OLD_ROWS[:-2])
        Circular.__table__.drop(self.engine)
        with self.assertRaisesRegex(ValueError, "migrate_m3"):
            migrate_m4.migrate(self.engine)
        self.assertEqual(len(self.databases()), 1)

        migrate_m3.migrate(self.engine)
        migrate_m4.migrate(self.engine)
        self.assertEqual(missing_milestone_4_parts(self.engine), [])
        self.assertEqual(len(snapshot(self.path)["users"]), 2)

    def test_missing_database_is_not_created(self):
        with self.assertRaisesRegex(ValueError, "not found"):
            migrate_m4.migrate(self.engine)
        self.assertFalse(self.path.exists())

    def test_unrelated_database_is_refused(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("CREATE TABLE something (id INTEGER)")
        with self.assertRaisesRegex(ValueError, "Milestone 3"):
            migrate_m4.migrate(self.engine)
        self.assertEqual(inspect(self.engine).get_table_names(), ["something"])


class InitDatabaseTests(MigrationCase):
    def run_init(self):
        with patch.object(init_db, "engine", self.engine), patch("builtins.print"):
            init_db.main()

    def test_new_database_is_complete(self):
        self.run_init()
        self.assertEqual(missing_milestone_4_parts(self.engine), [])
        self.run_init()  # Safe to repeat.

    def test_old_database_is_left_for_the_migration(self):
        self.make_old_database()
        before = snapshot(self.path)
        with self.assertRaisesRegex(SystemExit, "migrate_m4"):
            self.run_init()
        self.assertEqual(snapshot(self.path), before)


if __name__ == "__main__":
    unittest.main()
