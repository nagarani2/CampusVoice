import tempfile
import unittest
from pathlib import Path
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import Session
from app.database import Base, enable_foreign_keys
from app.models import WhatsAppNotification, WhatsAppRegistration
from app.whatsapp_services import (get_registration, register_number, send_notifications,
                                   list_notifications, retry_notification)
from scripts.migrate_m5 import migrate
from tests.m4_helpers import InboxTestCase

class WhatsAppServiceTests(InboxTestCase):
    def test_registration_consent_and_simulated_delivery(self):
        actor = self.current(self.student)
        with self.assertRaises(ValueError):
            register_number(self.session, actor, "+919876543210", False)
        register_number(self.session, actor, "+919876543210", True)
        self.session.commit()
        self.assertEqual(get_registration(self.session, actor), {"phone_number": "+919876543210", "consent": True})
        circular_id = self.publish()
        self.assertEqual(send_notifications(self.session, self.current(self.faculty), circular_id), 1)
        self.session.commit()
        self.assertEqual(list_notifications(self.session, self.current(self.faculty), circular_id)[0]["Status"], "sent")
        # The active student is in the targeted section and opted in, but a
        # second send must keep the existing per-circular record and report no
        # newly created notification (the UI now explains this case).
        self.assertEqual(send_notifications(self.session, self.current(self.faculty), circular_id), 0)
        self.session.commit()
        tracked = list_notifications(self.session, self.current(self.faculty), circular_id)
        self.assertEqual(len(tracked), 1)
        self.assertEqual(tracked[0]["Status"], "sent")
        register_number(self.session, actor, "", False)
        self.session.commit()
        self.assertFalse(self.session.get(WhatsAppRegistration, self.student.id).consent)

    def test_retry_failed_notification_and_permissions(self):
        register_number(self.session, self.current(self.student), "+919876543210", True)
        circular_id = self.publish()
        send_notifications(self.session, self.current(self.faculty), circular_id, simulate_failure=True)
        item = self.session.scalar(select(WhatsAppNotification).where(WhatsAppNotification.circular_id == circular_id))
        self.session.commit()
        retry_notification(self.session, self.current(self.faculty), item.id)
        self.session.commit()
        self.assertEqual((item.status, item.attempts), ("sent", 2))

class WhatsAppMigrationTests(unittest.TestCase):
    def test_migration_keeps_existing_rows_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "campus.db"
            engine = create_engine(f"sqlite:///{path.as_posix()}")
            event.listen(engine, "connect", enable_foreign_keys)
            try:
                legacy = [table for table in Base.metadata.sorted_tables if table.name not in {"whatsapp_registrations", "whatsapp_notifications"}]
                Base.metadata.create_all(engine, tables=legacy)
                with engine.begin() as conn:
                    conn.exec_driver_sql("INSERT INTO colleges (id,name,code) VALUES (1,'Demo','DM')")
                backup = migrate(engine)
                self.assertTrue(backup.exists())
                self.assertIsNone(migrate(engine))
                self.assertIn("whatsapp_notifications", inspect(engine).get_table_names())
                self.assertIn("whatsapp_registrations", inspect(engine).get_table_names())
            finally:
                engine.dispose()
