"""Shared helpers for the Milestone 4 tests. All data is fictional."""

from sqlalchemy import func, select

from app.circular_services import CircularDraft, approve_circular, create_draft
from app.inbox_services import acknowledge_circular
from app.models import CircularAcknowledgement, FacultySection, Student
from tests.m3_helpers import TELUGU_SUMMARY, CircularTestCase


class InboxTestCase(CircularTestCase):
    """Adds a third section and more students to the earlier test data.

    College AAA: faculty teaches SEC-1 and SEC-3, faculty_2 teaches SEC-2.
    Students: one and mate (SEC-1), two (SEC-2), three (SEC-3),
    inactive (SEC-1, deactivated).
    College BBB: other_faculty and other_student, also in a "SEC-1".
    """

    def setUp(self):
        super().setUp()
        self.section_3 = self.add_section(self.college, "SEC-3")
        self.session.add(
            FacultySection(
                college_id=self.college.id,
                faculty_user_id=self.faculty.id,
                section_id=self.section_3.id,
            )
        )
        self.mate = self.add_student(self.college, "mate", self.section_1, "A004")
        self.student_3 = self.add_student(self.college, "three", self.section_3, "A005")
        self.other_student = self.add_student(
            self.other_college, "otherstudent", self.other_section, "B001"
        )
        self.session.commit()

    def make_draft(self, user=None, title="Exam Fee Notice", sections=None):
        user = user or self.faculty
        draft: CircularDraft = create_draft(self.session, self.current(user))
        draft.fields.update(
            title=title,
            target_audience="Second year students",
            important_dates="2026-12-04: Last date to pay the fee",
            student_actions="Pay the exam fee",
            summary_en="Students must pay the exam fee on time.",
            summary_te=TELUGU_SUMMARY,
        )
        sections = [self.section_1] if sections is None else sections
        draft.section_ids = [section.id for section in sections]
        return draft

    def publish(self, user=None, title="Exam Fee Notice", sections=None) -> int:
        """Approve a circular and return its ID."""
        user = user or self.faculty
        draft = self.make_draft(user, title, sections)
        circular_id = approve_circular(self.session, self.current(user), draft)
        self.session.commit()
        return circular_id

    def acknowledge(self, circular_id, user=None) -> bool:
        actor = self.current(user or self.student)
        recorded = acknowledge_circular(self.session, actor, circular_id)
        self.session.commit()
        return recorded

    def move(self, user, section):
        record = self.session.scalar(select(Student).where(Student.user_id == user.id))
        record.section_id = section.id
        self.session.commit()

    def acknowledgement_count(self) -> int:
        return self.session.scalar(
            select(func.count()).select_from(CircularAcknowledgement)
        )
