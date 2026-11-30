"""Tests the Streamlit screens without opening a browser."""

import unittest

from streamlit.testing.v1 import AppTest

from app import database
from app.database import BASE_DIR, SessionLocal, engine
from tests.helpers import PASSWORD, DatabaseTestCase


class LoginScreenTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        # Point the app at the temporary database, then restore it afterwards.
        original_database_engine = database.engine
        database.engine = self.engine
        self.addCleanup(setattr, database, "engine", original_database_engine)
        SessionLocal.configure(bind=self.engine)
        self.addCleanup(SessionLocal.configure, bind=engine)

        self.app = self.start_app()

    def start_app(self):
        """Open the app as a brand-new browser tab would."""
        path = str(BASE_DIR / "streamlit_app.py")
        return AppTest.from_file(path, default_timeout=30).run()

    def log_in(self, email, password=PASSWORD, code="AAA"):
        self.app.text_input[0].input(code)
        self.app.text_input[1].input(email)
        self.app.text_input[2].input(password)
        self.app.button[0].click().run()
        self.assertEqual(len(self.app.exception), 0)

    def titles(self):
        return [title.value for title in self.app.title]

    def assert_logged_out(self):
        self.assertNotIn("auth", self.app.session_state)
        self.assertEqual(len(self.app.text_input), 3)

    def test_starts_on_login_page(self):
        self.assert_logged_out()

    def test_startup_seeds_demo_accounts_only_once(self):
        from sqlalchemy import func, select

        from app.models import College, User
        from scripts.seed import COLLEGE_CODE

        with self.session.bind.connect() as connection:
            # DatabaseTestCase's original college remains intact, and startup
            # adds the demo college and its accounts to the same test database.
            self.assertEqual(
                connection.scalar(
                    select(func.count()).select_from(College).where(
                        College.code == COLLEGE_CODE
                    )
                ),
                1,
            )
        demo_admin = self.session.scalar(
            select(User)
            .join(College)
            .where(College.code == COLLEGE_CODE, User.email == "admin@example.edu")
        )
        self.assertIsNotNone(demo_admin)
        demo_admin.full_name = "Preserve This Name"
        self.session.commit()

        self.app.run()

        self.session.expire_all()
        self.assertEqual(demo_admin.full_name, "Preserve This Name")
        self.assertEqual(
            self.session.scalar(
                select(func.count()).select_from(User).where(
                    User.email.like("student%@example.edu")
                )
            ),
            20,
        )

    def test_each_role_gets_its_own_dashboard(self):
        for name, title in [
            ("admin", "Admin dashboard"),
            ("faculty", "Faculty dashboard"),
            ("one", "Student dashboard"),
        ]:
            with self.subTest(user=name):
                self.app = self.start_app()
                self.log_in(f"{name}@example.edu")
                self.assertEqual(self.titles(), [title])

    def test_logout_returns_to_login_page(self):
        # Start already logged in, then press the logout button.
        self.app.session_state["auth"] = {
            "user_id": self.admin.id,
            "college_id": self.college.id,
        }
        self.app.run()
        self.assertEqual(self.titles(), ["Admin dashboard"])

        self.app.sidebar.button[0].click().run()
        self.assert_logged_out()

    def test_session_keeps_ids_only(self):
        self.log_in("admin@example.edu")
        self.assertEqual(
            self.app.session_state["auth"],
            {"user_id": self.admin.id, "college_id": self.college.id},
        )

    def test_invalid_password_shows_error(self):
        self.log_in("admin@example.edu", "wrong-password")
        self.assertIn("Login failed", self.app.error[0].value)
        self.assert_logged_out()

    def test_inactive_user_shows_error(self):
        self.log_in("inactive@example.edu")
        self.assertIn("Login failed", self.app.error[0].value)
        self.assert_logged_out()

    def test_empty_form_shows_error(self):
        self.app.button[0].click().run()
        self.assertIn("Enter your", self.app.error[0].value)
        self.assert_logged_out()

    def test_deactivated_while_logged_in(self):
        self.log_in("one@example.edu")
        self.student.is_active = False
        self.session.commit()
        self.app.run()
        self.assertEqual(len(self.app.warning), 1)
        self.assert_logged_out()


if __name__ == "__main__":
    unittest.main()
