"""Tests for logging in."""

import unittest
from dataclasses import fields

from app.auth import authenticate, get_current_user
from app.models import UserRole
from tests.helpers import OTHER_PASSWORD, PASSWORD, DatabaseTestCase


class LoginTests(DatabaseTestCase):
    def login(self, email, password=PASSWORD, code="AAA"):
        return authenticate(self.session, code, email, password)

    def test_valid_login_for_each_role(self):
        cases = [
            ("admin@example.edu", UserRole.ADMIN),
            ("faculty@example.edu", UserRole.FACULTY),
            ("one@example.edu", UserRole.STUDENT),
        ]
        for email, role in cases:
            with self.subTest(email=email):
                user = self.login(email)
                self.assertIsNotNone(user)
                self.assertEqual(user.role, role)
                self.assertEqual(user.college_id, self.college.id)

    def test_code_and_email_ignore_case_and_spaces(self):
        self.assertIsNotNone(self.login("  ADMIN@Example.edu ", code=" aaa "))

    def test_invalid_password(self):
        self.assertIsNone(self.login("admin@example.edu", "wrong-password"))

    def test_empty_and_very_long_passwords(self):
        self.assertIsNone(self.login("admin@example.edu", ""))
        self.assertIsNone(self.login("admin@example.edu", "x" * 200))

    def test_unknown_email_and_college(self):
        self.assertIsNone(self.login("nobody@example.edu"))
        self.assertIsNone(self.login("admin@example.edu", code="ZZZ"))

    def test_same_email_stays_in_its_own_college(self):
        user = self.login("admin@example.edu", OTHER_PASSWORD, "BBB")
        self.assertEqual(user.college_id, self.other_college.id)
        self.assertIsNone(self.login("admin@example.edu", OTHER_PASSWORD, "AAA"))
        self.assertIsNone(self.login("admin@example.edu", PASSWORD, "BBB"))

    def test_inactive_user_cannot_log_in(self):
        self.assertIsNone(self.login("inactive@example.edu"))

    def test_deactivation_ends_an_existing_login(self):
        user = self.login("one@example.edu")
        self.student.is_active = False
        self.session.commit()
        self.assertIsNone(
            get_current_user(self.session, user.user_id, user.college_id)
        )

    def test_user_cannot_be_loaded_through_another_college(self):
        self.assertIsNone(
            get_current_user(self.session, self.admin.id, self.other_college.id)
        )

    def test_no_password_is_stored_or_returned(self):
        self.assertNotEqual(self.admin.password_hash, PASSWORD)
        names = {field.name for field in fields(self.login("admin@example.edu"))}
        self.assertFalse(names & {"password", "password_hash"})


if __name__ == "__main__":
    unittest.main()
