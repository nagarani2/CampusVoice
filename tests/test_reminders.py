import tempfile
import unittest
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.database import Base, enable_foreign_keys
from app.models import CircularReminder
from app.reminder_services import (
    list_faculty_reminders,
    list_student_reminders,
    retry_reminder,
    run_due_reminders,
)
from app.whatsapp_services import register_number
from scripts.migrate_m6 import migrate
from tests.m4_helpers import InboxTestCase


class ReminderServiceTests(InboxTestCase):
    def make_reminder_circular(self):
        circular_id = self.publish()
        return circular_id

    def test_timing_target_sections_and_duplicate_prevention(self):
        circular_id = self.make_reminder_circular()
        register_number(self.session, self.current(self.student), "+919876543210", True)
        self.session.commit()

        self.assertEqual(run_due_reminders(self.session, date(2026, 11, 30)), 0)
        self.assertEqual(run_due_reminders(self.session, date(2026, 12, 1)), 2)
        self.session.commit()
        self.assertEqual(run_due_reminders(self.session, date(2026, 12, 1)), 0)
        self.assertEqual(run_due_reminders(self.session, date(2026, 12, 2)), 0)
        self.assertEqual(run_due_reminders(self.session, date(2026, 12, 3)), 2)
        self.session.commit()

        rows = self.session.scalars(
            select(CircularReminder).where(CircularReminder.circular_id == circular_id)
        ).all()
        self.assertEqual(len(rows), 4)
        self.assertEqual({row.days_before for row in rows}, {1, 3})
        self.assertEqual({row.student_user_id for row in rows}, {self.student.id, self.mate.id})
        self.assertNotIn(self.student_2.id, {row.student_user_id for row in rows})
        registered = [row for row in rows if row.student_user_id == self.student.id]
        self.assertTrue(all(row.whatsapp_status == "sent" for row in registered))
        unregistered = [row for row in rows if row.student_user_id == self.mate.id]
        self.assertTrue(all(row.whatsapp_status == "skipped" for row in unregistered))
        self.assertEqual(len(list_student_reminders(self.session, self.current(self.student))), 2)
        self.assertEqual(len(list_faculty_reminders(self.session, self.current(self.faculty), circular_id)), 4)

    def test_failed_whatsapp_reminder_can_be_retried(self):
        circular_id = self.make_reminder_circular()
        register_number(self.session, self.current(self.student), "+919876543210", True)
        self.session.commit()
        self.assertEqual(
            run_due_reminders(
                self.session, date(2026, 12, 1), simulate_whatsapp_failure=True
            ),
            2,
        )
        reminder = self.session.scalar(
            select(CircularReminder).where(
                CircularReminder.circular_id == circular_id,
                CircularReminder.student_user_id == self.student.id,
            )
        )
        self.assertEqual((reminder.whatsapp_status, reminder.whatsapp_attempts), ("failed", 1))
        retry_reminder(self.session, self.current(self.faculty), reminder.id, "whatsapp")
        self.session.commit()
        self.assertEqual((reminder.whatsapp_status, reminder.whatsapp_attempts), ("sent", 2))


class ReminderMigrationTests(unittest.TestCase):
    def test_migration_is_backup_first_additive_and_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "campus.db"
            engine = create_engine(f"sqlite:///{path.as_posix()}")
            event.listen(engine, "connect", enable_foreign_keys)
            try:
                legacy = [table for table in Base.metadata.sorted_tables if table.name != "circular_reminders"]
                Base.metadata.create_all(engine, tables=legacy)
                with engine.begin() as connection:
                    connection.exec_driver_sql("INSERT INTO colleges (id,name,code) VALUES (1,'Demo','DM')")
                backup = migrate(engine)
                self.assertTrue(backup and backup.exists())
                self.assertIsNone(migrate(engine))
                self.assertIn("circular_reminders", __import__("sqlalchemy").inspect(engine).get_table_names())
                with engine.connect() as connection:
                    self.assertEqual(connection.exec_driver_sql("SELECT COUNT(*) FROM colleges").scalar_one(), 1)
            finally:
                engine.dispose()
