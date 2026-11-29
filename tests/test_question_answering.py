import tempfile
import unittest
import os
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, event, select

from app.ai_service import GroundedAnswer, answer_question
from app import ai_service
from app.circular_services import approve_circular, create_draft
from app.auth import PermissionDeniedError
from app.database import Base, enable_foreign_keys
from app.models import Circular, CircularSourcePage, StudentQuestion
from app.question_services import (
    NO_EVIDENCE_ANSWER,
    list_faculty_questions,
    list_student_questions,
    submit_question,
    update_question_status,
)
from scripts.migrate_m7 import migrate
from tests.m3_helpers import FakeClient, make_pdf
from tests.m4_helpers import InboxTestCase


class QuestionAnsweringTests(InboxTestCase):
    def publish_with_page(self, faculty=None, sections=None):
        circular_id = self.publish(user=faculty, sections=sections)
        circular = self.session.get(Circular, circular_id)
        self.session.add(CircularSourcePage(
            college_id=circular.college_id,
            circular_id=circular_id,
            page_number=2,
            text="The last date to pay the exam fee is 2026-12-04.",
        ))
        self.session.commit()
        return circular_id

    def test_approval_persists_page_text_from_uploaded_pdf(self):
        draft = create_draft(
            self.session, self.current(self.faculty),
            filename="exam.pdf", data=make_pdf(), use_ai=False,
        )
        draft.fields.update(
            title="Exam Fee Notice",
            target_audience="Second year students",
            important_dates="2026-12-04: Last date to pay the fee",
            student_actions="Pay the exam fee",
            summary_en="Second year students should pay the exam fee by the last date.",
            summary_te="",
        )
        draft.section_ids = [self.section_1.id]
        circular_id = approve_circular(self.session, self.current(self.faculty), draft)
        self.session.commit()
        page = self.session.scalar(select(CircularSourcePage).where(CircularSourcePage.circular_id == circular_id))
        self.assertEqual(page.page_number, 1)
        self.assertIn("Last date to pay", page.text)

    def test_gemini_adapter_uses_grounded_json_contract(self):
        client = FakeClient(reply=GroundedAnswer(answerable=True, answer="Pay by 4 December.").model_dump_json())
        evidence = [{"title": "Fee Notice", "page_number": 1, "excerpt": "Pay by 2026-12-04."}]
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}), patch.object(
            ai_service, "_create_client", return_value=client
        ):
            result = answer_question("When should I pay?", evidence)
        self.assertTrue(result.answerable)
        self.assertEqual(result.answer, "Pay by 4 December.")
        self.assertEqual(client.requests[0]["config"].response_mime_type, "application/json")
        self.assertIn("never infer", client.requests[0]["config"].system_instruction.lower())

    def test_answer_uses_approved_page_and_cites_real_source(self):
        circular_id = self.publish_with_page()
        answer = GroundedAnswer(answerable=True, answer="Pay the exam fee by 4 December 2026.")
        with patch("app.question_services.answer_question", return_value=answer) as generate:
            saved = submit_question(
                self.session, self.current(self.student),
                "When is the last date to pay the exam fee?", "answer-token",
            )
        generate.assert_called_once()
        supplied = generate.call_args.args[1]
        self.assertEqual(supplied[0]["circular_id"], circular_id)
        self.assertEqual(supplied[0]["page_number"], 2)
        self.assertIn("2026-12-04", supplied[0]["excerpt"])
        self.assertEqual(saved["status"], "answered")
        self.assertEqual(saved["sources"][0]["title"], "Exam Fee Notice")
        self.assertEqual(saved["sources"][0]["page_number"], 2)

    def test_missing_evidence_is_refused_and_duplicate_submission_is_idempotent(self):
        self.publish_with_page()
        with patch("app.question_services.answer_question") as generate:
            first = submit_question(
                self.session, self.current(self.student),
                "Where is the Chancellor's office?", "refresh-token",
            )
            second = submit_question(
                self.session, self.current(self.student),
                "Where is the Chancellor's office?", "refresh-token",
            )
        generate.assert_not_called()
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["status"], "unanswered")
        self.assertEqual(first["answer"], NO_EVIDENCE_ANSWER)
        self.assertEqual(len(list_student_questions(self.session, self.current(self.student))), 1)

    def test_section_access_and_faculty_review_permissions(self):
        other_section_circular = self.publish_with_page(
            faculty=self.faculty_2, sections=[self.section_2]
        )
        self.assertIsNotNone(other_section_circular)
        with patch("app.question_services.answer_question") as generate:
            question = submit_question(
                self.session, self.current(self.student),
                "What is the exam fee deadline?", "section-token",
            )
        generate.assert_not_called()
        self.assertEqual(question["status"], "unanswered")

        # Questions stay scoped to the student's section at submission time.
        own_question = submit_question(
            self.session, self.current(self.student_2),
            "Where can I collect the hall ticket?", "faculty-scope-token",
        )
        rows_for_faculty_1 = list_faculty_questions(self.session, self.current(self.faculty))
        self.assertNotIn(own_question["id"], [row["id"] for row in rows_for_faculty_1])
        rows_for_faculty_2 = list_faculty_questions(self.session, self.current(self.faculty_2))
        self.assertIn(own_question["id"], [row["id"] for row in rows_for_faculty_2])
        with self.assertRaises(PermissionDeniedError):
            update_question_status(self.session, self.current(self.faculty), own_question["id"], "resolved")
        update_question_status(self.session, self.current(self.faculty_2), own_question["id"], "reviewed")
        self.session.commit()
        status = self.session.scalar(select(StudentQuestion.status).where(StudentQuestion.id == own_question["id"]))
        self.assertEqual(status, "reviewed")


class QuestionMigrationTests(unittest.TestCase):
    def test_m7_migration_preserves_m6_rows_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "campus.db"
            engine = create_engine(f"sqlite:///{path.as_posix()}")
            event.listen(engine, "connect", enable_foreign_keys)
            try:
                new_tables = {"circular_source_pages", "student_questions"}
                old_tables = [table for table in Base.metadata.sorted_tables if table.name not in new_tables]
                Base.metadata.create_all(engine, tables=old_tables)
                with engine.begin() as connection:
                    connection.exec_driver_sql("INSERT INTO colleges (id,name,code) VALUES (1,'Demo','DM')")
                backup = migrate(engine)
                self.assertTrue(backup and backup.exists())
                self.assertIsNone(migrate(engine))
                with engine.connect() as connection:
                    self.assertEqual(connection.exec_driver_sql("SELECT COUNT(*) FROM colleges").scalar_one(), 1)
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
