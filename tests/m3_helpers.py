"""Shared helpers for the Milestone 3 tests. No test calls the real Gemini API."""

import os
from unittest.mock import patch

import pymupdf

from app.circular_schemas import CircularDetails, ImportantDate
from app.models import FacultySection, UserRole
from tests.helpers import DatabaseTestCase

CIRCULAR_TEXT = (
    "Test College Circular. Exam fee payment for all second year students.\n"
    "Last date to pay the fee is 4 December 2026."
)
TELUGU_SUMMARY = "విద్యార్థులు పరీక్ష ఫీజు చెల్లించాలి."


def make_pdf(text=CIRCULAR_TEXT, pages=1, password=None) -> bytes:
    """Build a small PDF in memory. Use text="" for pages without text."""
    with pymupdf.open() as document:
        for _ in range(pages):
            page = document.new_page()
            if text:
                page.insert_text((50, 72), text)
        if password:
            return document.tobytes(
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw=password,
                owner_pw=password,
            )
        return document.tobytes()


def ai_details() -> CircularDetails:
    """A pretend Gemini answer."""
    return CircularDetails(
        title="Exam Fee Payment",
        target_audience="All second year students",
        important_dates=[
            ImportantDate(date="2026-12-04", description="Last date to pay the fee")
        ],
        student_actions=["Pay the exam fee", "Keep the receipt"],
        summary_en="Second year students must pay the exam fee on time.",
        summary_te=TELUGU_SUMMARY,
    )


class FakeClient:
    """Stands in for genai.Client and records what was sent."""

    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.requests = []
        self.models = self

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return False

    def generate_content(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return type("Reply", (), {"text": self.reply})()


def hide_real_api_key(test_case) -> None:
    """Remove Gemini settings for one test, then restore them."""
    patcher = patch.dict(os.environ)
    patcher.start()
    test_case.addCleanup(patcher.stop)
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL"):
        os.environ.pop(name, None)


class CircularTestCase(DatabaseTestCase):
    """The Milestone 2 test data, plus two more faculty members."""

    def setUp(self):
        super().setUp()
        hide_real_api_key(self)
        self.faculty_2 = self.add_user(self.college, "faculty2", UserRole.FACULTY)
        self.other_faculty = self.add_user(
            self.other_college, "faculty", UserRole.FACULTY
        )
        self.session.add(
            FacultySection(
                college_id=self.other_college.id,
                faculty_user_id=self.other_faculty.id,
                section_id=self.other_section.id,
            )
        )
        # Since Milestone 4, approving needs at least one assigned section.
        self.session.add(
            FacultySection(
                college_id=self.college.id,
                faculty_user_id=self.faculty_2.id,
                section_id=self.section_2.id,
            )
        )
        self.session.commit()
