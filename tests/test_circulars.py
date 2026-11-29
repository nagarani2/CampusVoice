"""Tests for drafts, manual fallback, approval, saving and access control."""

import hashlib
import unittest
from dataclasses import replace
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.ai_service import AIExtractionError
from app.auth import PermissionDeniedError
from app.circular_schemas import LIMITS
from app.circular_services import (
    CircularValidationError,
    DuplicateCircularError,
    approve_circular,
    create_draft,
    list_my_circulars,
)
from app.dashboard_services import get_faculty_sections
from app.models import Circular, ExtractionMethod, UserRole
from app.pdf_service import InvalidUploadError
from tests.m3_helpers import TELUGU_SUMMARY, CircularTestCase, ai_details, make_pdf

AI_FUNCTION = "app.circular_services.extract_circular_details"


class CircularCase(CircularTestCase):
    def draft(self, user=None, data=None, use_ai=True):
        actor = self.current(user or self.faculty)
        data = make_pdf() if data is None else data
        with patch(AI_FUNCTION, return_value=ai_details()):
            return create_draft(self.session, actor, "notice.pdf", data, use_ai)

    def approve(self, draft, user=None):
        actor = self.current(user or self.faculty)
        if not draft.section_ids:  # Send it to the faculty member's sections.
            sections = get_faculty_sections(self.session, actor)
            draft.section_ids = [section["id"] for section in sections]
        circular_id = approve_circular(self.session, actor, draft)
        self.session.commit()
        return circular_id

    def count(self):
        return self.session.scalar(select(func.count()).select_from(Circular))

    def fill(self, draft):
        draft.fields.update(
            title="Typed title",
            target_audience="Everyone",
            summary_en="Typed summary of the circular.",
        )
        return draft


class DraftTests(CircularCase):
    def test_ai_fills_all_fields_and_saves_nothing(self):
        draft = self.draft()
        self.assertEqual(draft.method, ExtractionMethod.AI)
        self.assertEqual(draft.fields["title"], "Exam Fee Payment")
        self.assertEqual(
            draft.fields["important_dates"], "2026-12-04: Last date to pay the fee"
        )
        self.assertEqual(
            draft.fields["student_actions"], "Pay the exam fee\nKeep the receipt"
        )
        self.assertEqual(draft.fields["summary_te"], TELUGU_SUMMARY)
        self.assertIn("4 December 2026", draft.source_text)
        self.assertEqual(self.count(), 0)

    def test_long_ai_values_are_trimmed(self):
        details = ai_details().model_copy(update={"title": "x" * 999})
        with patch(AI_FUNCTION, return_value=details):
            draft = create_draft(
                self.session, self.current(self.faculty), "a.pdf", make_pdf(), True
            )
        self.assertEqual(len(draft.fields["title"]), LIMITS["title"])

    def test_gemini_failure_falls_back_to_manual(self):
        with patch(AI_FUNCTION, side_effect=AIExtractionError("Gemini failed.")):
            draft = create_draft(
                self.session, self.current(self.faculty), "a.pdf", make_pdf(), True
            )
        self.assertEqual(draft.method, ExtractionMethod.MANUAL)
        self.assertEqual(set(draft.fields.values()), {""})
        self.assertIn("Gemini failed", draft.notices[0])
        self.assertTrue(draft.source_text)
        self.approve(self.fill(draft))
        self.assertEqual(self.session.scalar(select(Circular)).extraction_method,
                         "manual")

    def test_missing_api_key_falls_back_to_manual(self):
        draft = create_draft(
            self.session, self.current(self.faculty), "a.pdf", make_pdf(), True
        )
        self.assertEqual(draft.method, ExtractionMethod.MANUAL)
        self.assertIn("API key is not set", draft.notices[0])

    def test_unreadable_pdf_falls_back_without_calling_gemini(self):
        with patch(AI_FUNCTION) as ai:
            draft = create_draft(
                self.session,
                self.current(self.faculty),
                "scan.pdf",
                make_pdf(text=""),
                True,
            )
        ai.assert_not_called()
        self.assertEqual(draft.method, ExtractionMethod.MANUAL)
        self.assertIn("scanned", draft.notices[0])

    def test_manual_entry_with_a_pdf_does_not_call_gemini(self):
        with patch(AI_FUNCTION) as ai:
            create_draft(
                self.session, self.current(self.faculty), "a.pdf", make_pdf()
            )
        ai.assert_not_called()

    def test_manual_entry_without_a_pdf(self):
        draft = create_draft(self.session, self.current(self.faculty))
        self.approve(self.fill(draft))
        saved = self.session.scalar(select(Circular))
        self.assertIsNone(saved.original_filename)
        self.assertIsNone(saved.file_sha256)
        # A second circular without a file is also allowed.
        self.approve(self.fill(create_draft(self.session,
                                            self.current(self.faculty))))
        self.assertEqual(self.count(), 2)

    def test_ai_needs_a_file(self):
        with self.assertRaisesRegex(ValueError, "Choose a PDF"):
            create_draft(self.session, self.current(self.faculty), use_ai=True)

    def test_invalid_file_is_rejected(self):
        with self.assertRaises(InvalidUploadError):
            self.draft(data=b"not a pdf")

    def test_folder_names_are_removed(self):
        draft = create_draft(
            self.session,
            self.current(self.faculty),
            "..\\..\\secret/notice.pdf",
            make_pdf(),
        )
        self.assertEqual(draft.filename, "notice.pdf")


class SavingTests(CircularCase):
    def test_approval_saves_all_details(self):
        data = make_pdf()
        draft = self.draft(data=data)
        draft.fields["title"] = "  Edited by faculty  "
        circular_id = self.approve(draft)

        saved = self.session.get(Circular, circular_id)
        self.assertEqual(saved.title, "Edited by faculty")
        self.assertEqual(saved.college_id, self.college.id)
        self.assertEqual(saved.faculty_user_id, self.faculty.id)
        self.assertEqual(saved.status, "approved")
        self.assertEqual(saved.extraction_method, "ai")
        self.assertEqual(saved.summary_te, TELUGU_SUMMARY)
        self.assertEqual(saved.original_filename, "notice.pdf")
        self.assertEqual(saved.file_sha256, hashlib.sha256(data).hexdigest())
        self.assertIsInstance(saved.uploaded_at, datetime)
        self.assertLessEqual(saved.uploaded_at, saved.approved_at)

    def test_required_fields(self):
        for name in ("title", "target_audience", "summary_en"):
            draft = self.draft()
            draft.fields[name] = "   "
            with self.subTest(field=name):
                with self.assertRaises(CircularValidationError):
                    self.approve(draft)
        self.assertEqual(self.count(), 0)

    def test_too_long_field(self):
        draft = self.draft()
        draft.fields["title"] = "x" * (LIMITS["title"] + 1)
        with self.assertRaises(CircularValidationError):
            self.approve(draft)

    def test_optional_fields_may_be_empty(self):
        draft = self.draft()
        draft.fields.update(important_dates="", student_actions="", summary_te="")
        self.approve(draft)
        self.assertEqual(self.count(), 1)

    def test_same_pdf_cannot_be_approved_twice(self):
        data = make_pdf()
        first, second = self.draft(data=data), self.draft(data=data)
        self.approve(first)
        with self.assertRaises(DuplicateCircularError):
            self.approve(second, self.faculty_2)
        with self.assertRaises(DuplicateCircularError):
            self.draft(self.faculty_2, data)
        self.assertEqual(self.count(), 1)

    def test_duplicate_is_found_before_gemini_is_called(self):
        data = make_pdf()
        self.approve(self.draft(data=data))
        with patch(AI_FUNCTION) as ai, self.assertRaises(DuplicateCircularError):
            create_draft(
                self.session, self.current(self.faculty), "a.pdf", data, True
            )
        ai.assert_not_called()

    def test_other_college_may_use_the_same_pdf(self):
        data = make_pdf()
        self.approve(self.draft(data=data))
        self.approve(self.draft(self.other_faculty, data), self.other_faculty)
        self.assertEqual(self.count(), 2)

    def test_database_rejects_faculty_from_another_college(self):
        now = datetime(2026, 1, 1)
        self.session.add(
            Circular(
                college_id=self.college.id,
                faculty_user_id=self.other_faculty.id,
                title="Wrong", target_audience="All", important_dates="",
                student_actions="", summary_en="Wrong college.", summary_te="",
                extraction_method="manual", status="approved",
                uploaded_at=now, approved_at=now,
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()


class CircularAccessTests(CircularCase):
    def assert_all_denied(self, actor):
        # A valid draft made by someone else must not help the actor save it.
        draft = self.draft(self.faculty_2)
        with patch(AI_FUNCTION) as ai:
            with self.assertRaises(PermissionDeniedError):
                create_draft(self.session, actor, "a.pdf", make_pdf(), True)
        ai.assert_not_called()
        with self.assertRaises(PermissionDeniedError):
            approve_circular(self.session, actor, draft)
        with self.assertRaises(PermissionDeniedError):
            list_my_circulars(self.session, actor)
        self.assertEqual(self.count(), 0)

    def test_admin_is_denied(self):
        self.assert_all_denied(self.current(self.admin))

    def test_student_is_denied(self):
        self.assert_all_denied(self.current(self.student))

    def test_not_logged_in_is_denied(self):
        self.assert_all_denied(None)

    def test_faked_role_is_denied(self):
        self.assert_all_denied(
            replace(self.current(self.student), role=UserRole.FACULTY)
        )

    def test_faked_college_is_denied(self):
        self.assert_all_denied(
            replace(self.current(self.faculty), college_id=self.other_college.id)
        )

    def test_deactivated_faculty_is_denied(self):
        actor = self.current(self.faculty)
        self.faculty.is_active = False
        self.session.commit()
        self.assert_all_denied(actor)

    def test_faculty_sees_only_own_circulars(self):
        self.approve(self.draft())
        mine = list_my_circulars(self.session, self.current(self.faculty))
        self.assertEqual([item["title"] for item in mine], ["Exam Fee Payment"])
        self.assertIn("IST", mine[0]["approved_at"])
        for other in (self.faculty_2, self.other_faculty):
            with self.subTest(user=other.id):
                self.assertEqual(
                    list_my_circulars(self.session, self.current(other)), []
                )


if __name__ == "__main__":
    unittest.main()
