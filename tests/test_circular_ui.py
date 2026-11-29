"""Tests the faculty circular page without opening a browser."""

import os
import unittest
from unittest.mock import patch

from google.genai import errors
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from app import ai_service
from app.database import BASE_DIR, SessionLocal, engine
from app.models import Circular
from tests.m3_helpers import (
    TELUGU_SUMMARY,
    CircularTestCase,
    FakeClient,
    ai_details,
    make_pdf,
)


class CircularPageTests(CircularTestCase):
    def setUp(self):
        super().setUp()
        SessionLocal.configure(bind=self.engine)
        self.addCleanup(SessionLocal.configure, bind=engine)

    def open_app(self, user, page="Upload circular"):
        """Start the app already logged in, and choose a page if offered."""
        path = str(BASE_DIR / "streamlit_app.py")
        self.app = AppTest.from_file(path, default_timeout=30)
        self.app.session_state["auth"] = {
            "user_id": user.id,
            "college_id": user.college_id,
        }
        self.app.run()
        if page and len(self.app.sidebar.radio):
            self.app.sidebar.radio[0].set_value(page).run()

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertEqual(len(self.app.exception), 0)

    def box(self, label):
        boxes = list(self.app.text_input) + list(self.app.text_area)
        return next(box for box in boxes if box.label.startswith(label))

    def upload(self, data, name="notice.pdf"):
        self.app.file_uploader[0].upload(name, data, "application/pdf").run()

    def saved(self):
        return self.session.scalars(select(Circular)).all()

    def approve(self):
        self.app.multiselect[0].set_value([self.section_1.id]).run()
        self.app.checkbox[0].check().run()
        self.click("Approve and save")

    def fill_required_fields(self):
        self.box("Circular title").input("Holiday notice")
        self.box("Target audience").input("All students")
        self.box("English summary").input("The college is closed on Friday.")

    def test_only_faculty_get_the_page(self):
        self.open_app(self.faculty, page=None)
        self.assertEqual(self.app.title[0].value, "Faculty dashboard")
        self.assertEqual(len(self.app.sidebar.radio), 1)
        for user in (self.admin, self.student):
            with self.subTest(email=user.email):
                self.open_app(user)
                self.assertEqual(len(self.app.sidebar.radio), 0)
                self.assertNotEqual(self.app.title[0].value, "Upload circular")

    def test_forced_page_choice_does_not_help_a_student(self):
        self.open_app(self.student, page=None)
        self.app.session_state["faculty_page"] = "Upload circular"
        self.app.run()
        self.assertEqual(self.app.title[0].value, "Student dashboard")

    def test_upload_extract_edit_approve_and_save(self):
        os.environ["GEMINI_API_KEY"] = "fake-key-for-tests"
        client = FakeClient(reply=ai_details().model_dump_json())
        self.open_app(self.faculty)
        self.upload(make_pdf())
        with patch.object(ai_service, "_create_client", return_value=client):
            self.click("Extract with AI")

        self.assertEqual(self.box("Circular title").value, "Exam Fee Payment")
        self.assertEqual(self.box("Telugu summary").value, TELUGU_SUMMARY)
        self.assertEqual(self.saved(), [])

        self.box("Circular title").input("Exam Fee Notice")
        self.approve()

        self.assertIn("Success", self.app.success[0].value)
        self.assertEqual([c.title for c in self.saved()], ["Exam Fee Notice"])
        self.assertEqual(len(self.app.file_uploader), 1)  # Ready for the next one.
        self.assertIn("Exam Fee Notice", self.app.expander[0].label)

    def test_failed_ai_allows_manual_entry(self):
        self.open_app(self.faculty)
        self.upload(make_pdf())
        self.click("Extract with AI")  # No API key is set.
        self.assertIn("API key is not set", self.app.warning[0].value)
        self.fill_required_fields()
        self.approve()
        self.assertEqual(self.saved()[0].extraction_method, "manual")

    def test_repeated_504_allows_manual_entry(self):
        os.environ["GEMINI_API_KEY"] = "fake-key-for-tests"
        error = errors.APIError(504, {"error": {"message": "Deadline expired"}})
        client = FakeClient(error=error)
        self.open_app(self.faculty)
        self.upload(make_pdf())
        with (
            patch.object(ai_service, "_create_client", return_value=client),
            patch.object(ai_service, "sleep"),
            self.assertLogs("app.ai_service"),
        ):
            self.click("Extract with AI")

        self.assertEqual(len(client.requests), 3)
        warning = self.app.warning[0].value
        self.assertIn("error 504", warning)
        self.assertIn("Enter the details manually", warning)
        self.assertNotIn("fake-key-for-tests", warning)
        self.fill_required_fields()
        self.approve()
        self.assertEqual(self.saved()[0].extraction_method, "manual")

    def test_manual_entry_without_a_file(self):
        self.open_app(self.faculty)
        self.click("Enter details manually")
        self.fill_required_fields()
        self.approve()
        self.assertEqual(len(self.saved()), 1)

    def test_cannot_approve_without_confirmation(self):
        self.open_app(self.faculty)
        self.click("Enter details manually")
        self.fill_required_fields()
        self.click("Approve and save")
        self.assertIn("confirmation", self.app.error[0].value)
        self.assertEqual(self.saved(), [])

    def test_validation_error_keeps_typed_text(self):
        self.open_app(self.faculty)
        self.click("Enter details manually")
        self.box("Circular title").input("Only a title")
        self.approve()
        self.assertIn("Target audience", self.app.error[0].value)
        self.assertEqual(self.box("Circular title").value, "Only a title")
        self.assertEqual(self.saved(), [])

    def test_draft_survives_changing_pages(self):
        self.open_app(self.faculty)
        self.click("Enter details manually")
        self.box("Circular title").input("Keep me").run()
        self.app.sidebar.radio[0].set_value("Dashboard").run()
        self.app.sidebar.radio[0].set_value("Upload circular").run()
        self.assertEqual(self.box("Circular title").value, "Keep me")

    def test_discard_saves_nothing(self):
        self.open_app(self.faculty)
        self.click("Enter details manually")
        self.click("Discard draft")
        self.assertIn("Nothing was saved", self.app.success[0].value)
        self.assertEqual(self.saved(), [])

    def test_buttons_without_a_file(self):
        self.open_app(self.faculty)
        self.click("Extract with AI")
        self.assertIn("Choose a PDF", self.app.error[0].value)

    def test_fake_pdf_shows_error(self):
        self.open_app(self.faculty)
        self.upload(b"plain text")
        self.click("Extract with AI")
        self.assertIn("not a real PDF", self.app.error[0].value)

    def test_logout_removes_the_draft(self):
        self.open_app(self.faculty)
        self.click("Enter details manually")
        self.click("Log out")
        self.assertNotIn("circular_draft", self.app.session_state)


if __name__ == "__main__":
    unittest.main()
