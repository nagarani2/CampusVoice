"""Tests for section targeting, the student inbox, acknowledgements and access."""

import unittest
from dataclasses import replace
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth import PermissionDeniedError
from app.circular_services import (
    CircularValidationError,
    approve_circular,
    list_my_circulars,
    send_circular_to_sections,
)
from app.inbox_services import (
    acknowledge_circular,
    get_acknowledgement_status,
    list_student_circulars,
)
from app.models import (
    Circular,
    CircularAcknowledgement,
    CircularSection,
    FacultySection,
    Student,
    UserRole,
)
from app.time_utils import utc_now
from tests.m3_helpers import TELUGU_SUMMARY
from tests.m4_helpers import InboxTestCase

NOW = "app.inbox_services.utc_now"


class Case(InboxTestCase):
    def inbox(self, user):
        return list_student_circulars(self.session, self.current(user))

    def titles(self, user):
        return [item["title"] for item in self.inbox(user)]

    def status(self, circular_id, user=None):
        actor = self.current(user or self.faculty)
        return get_acknowledgement_status(self.session, actor, circular_id)

    def rolls(self, rows):
        return [row["Roll number"] for row in rows]

    def count(self, model):
        return self.session.scalar(select(func.count()).select_from(model))

    def add_unsent_circular(self, user=None):
        """A circular as Milestone 3 saved it: approved, with no sections."""
        user = user or self.faculty
        moment = datetime(2026, 11, 1, 4, 0)
        circular = Circular(
            college_id=user.college_id,
            faculty_user_id=user.id,
            title="Old circular",
            target_audience="All students",
            important_dates="",
            student_actions="",
            summary_en="Saved before Milestone 4.",
            summary_te="",
            extraction_method="manual",
            status="approved",
            uploaded_at=moment,
            approved_at=moment,
        )
        self.session.add(circular)
        self.session.commit()
        return circular.id


class TargetingTests(Case):
    def test_only_chosen_section_sees_the_circular(self):
        self.publish()
        self.assertEqual(self.titles(self.student), ["Exam Fee Notice"])
        self.assertEqual(self.titles(self.mate), ["Exam Fee Notice"])
        for user in (self.student_2, self.student_3, self.other_student):
            with self.subTest(email=user.email):
                self.assertEqual(self.inbox(user), [])

    def test_several_sections(self):
        self.publish(sections=[self.section_1, self.section_3])
        self.assertEqual(len(self.inbox(self.student)), 1)
        self.assertEqual(len(self.inbox(self.student_3)), 1)
        self.assertEqual(self.inbox(self.student_2), [])

    def test_repeated_section_ids_are_saved_once(self):
        self.publish(sections=[self.section_1, self.section_1])
        self.assertEqual(self.count(CircularSection), 1)

    def test_same_section_name_in_another_college_is_separate(self):
        self.publish(title="College A")
        self.publish(
            self.other_faculty, title="College B", sections=[self.other_section]
        )
        self.assertEqual(self.titles(self.student), ["College A"])
        self.assertEqual(self.titles(self.other_student), ["College B"])

    def test_newest_upload_comes_first(self):
        self.publish(title="First")
        self.publish(title="Second")
        self.assertEqual(self.titles(self.student), ["Second", "First"])

    def test_inbox_has_the_required_details(self):
        circular_id = self.publish()
        saved = self.session.get(Circular, circular_id)
        saved.uploaded_at = datetime(2026, 11, 29, 20, 0)  # UTC
        self.session.commit()
        self.assertEqual(
            self.inbox(self.student),
            [
                {
                    "id": circular_id,
                    "title": "Exam Fee Notice",
                    "uploaded_at": "30 Nov 2026, 01:30 AM IST",
                    "important_dates": "2026-12-04: Last date to pay the fee",
                    "student_actions": "Pay the exam fee",
                    "summary_en": "Students must pay the exam fee on time.",
                    "summary_te": TELUGU_SUMMARY,
                    "acknowledged_at": None,
                }
            ],
        )

    def test_moving_section_changes_the_inbox(self):
        self.publish()
        self.move(self.student, self.section_2)
        self.assertEqual(self.inbox(self.student), [])

    def test_unsent_circular_is_hidden_from_students(self):
        self.add_unsent_circular()
        for user in (self.student, self.student_2, self.student_3):
            self.assertEqual(self.inbox(user), [])

    def test_student_without_a_record_sees_nothing(self):
        circular_id = self.publish()
        loner = self.add_user(self.college, "loner", UserRole.STUDENT)
        self.session.commit()
        self.assertEqual(self.inbox(loner), [])
        with self.assertRaises(PermissionDeniedError):
            self.acknowledge(circular_id, loner)


class ApprovalSectionTests(Case):
    def assert_nothing_saved(self):
        self.session.rollback()
        self.assertEqual(self.count(Circular), 0)
        self.assertEqual(self.count(CircularSection), 0)

    def test_a_section_is_required(self):
        with self.assertRaisesRegex(CircularValidationError, "at least one"):
            self.publish(sections=[])
        self.assert_nothing_saved()

    def test_unassigned_section_is_refused(self):
        for sections in (
            [self.section_2],
            [self.section_1, self.section_2],
            [self.other_section],
        ):
            with self.subTest(sections=[s.id for s in sections]):
                with self.assertRaises(PermissionDeniedError):
                    self.publish(sections=sections)
                self.assert_nothing_saved()

    def test_unknown_section_id_is_refused(self):
        draft = self.make_draft()
        draft.section_ids = [99999]
        with self.assertRaises(PermissionDeniedError):
            approve_circular(self.session, self.current(self.faculty), draft)
        self.assert_nothing_saved()

    def test_faculty_list_shows_sections(self):
        self.publish(sections=[self.section_3, self.section_1])
        rows = list_my_circulars(self.session, self.current(self.faculty))
        self.assertEqual(rows[0]["sections"], ["SEC-1", "SEC-3"])

    def test_database_rejects_a_section_from_another_college(self):
        circular_id = self.publish()
        self.session.add(
            CircularSection(
                college_id=self.college.id,
                circular_id=circular_id,
                section_id=self.other_section.id,
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()

    def test_database_rejects_a_circular_from_another_college(self):
        circular_id = self.publish()
        self.session.add(
            CircularSection(
                college_id=self.other_college.id,
                circular_id=circular_id,
                section_id=self.other_section.id,
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()


class SendOldCircularTests(Case):
    def send(self, circular_id, sections, user=None):
        actor = self.current(user or self.faculty)
        send_circular_to_sections(
            self.session, actor, circular_id, [s.id for s in sections]
        )
        self.session.commit()

    def test_owner_can_send_it_once(self):
        circular_id = self.add_unsent_circular()
        self.send(circular_id, [self.section_1])
        self.assertEqual(self.titles(self.student), ["Old circular"])
        self.assertEqual(self.inbox(self.student_3), [])
        with self.assertRaisesRegex(CircularValidationError, "already been sent"):
            self.send(circular_id, [self.section_3])
        self.assertEqual(self.inbox(self.student_3), [])

    def test_sections_are_checked(self):
        circular_id = self.add_unsent_circular()
        with self.assertRaises(CircularValidationError):
            self.send(circular_id, [])
        for section in (self.section_2, self.other_section):
            with self.assertRaises(PermissionDeniedError):
                self.send(circular_id, [section])
        self.assertEqual(self.count(CircularSection), 0)

    def test_only_the_owner_can_send(self):
        circular_id = self.add_unsent_circular()
        for user, section in [
            (self.faculty_2, self.section_2),
            (self.other_faculty, self.other_section),
            (self.admin, self.section_1),
            (self.student, self.section_1),
        ]:
            with self.subTest(email=user.email, college=user.college_id):
                with self.assertRaises(PermissionDeniedError):
                    self.send(circular_id, [section], user)
        self.assertEqual(self.count(CircularSection), 0)


class AcknowledgeTests(Case):
    def test_saves_who_when_and_which_section(self):
        circular_id = self.publish()
        moment = datetime(2026, 11, 29, 6, 15)
        with patch(NOW, return_value=moment):
            self.assertTrue(self.acknowledge(circular_id))

        self.session.rollback()  # Only committed rows survive this.
        row = self.session.scalars(select(CircularAcknowledgement)).one()
        self.assertEqual(row.circular_id, circular_id)
        self.assertEqual(row.student_user_id, self.student.id)
        self.assertEqual(row.college_id, self.college.id)
        self.assertEqual(row.section_id, self.section_1.id)
        self.assertEqual(row.acknowledged_at, moment)
        self.assertEqual(
            self.inbox(self.student)[0]["acknowledged_at"],
            "29 Nov 2026, 11:45 AM IST",
        )

    def test_time_is_set_by_the_server_in_utc(self):
        circular_id = self.publish()
        before = utc_now().replace(microsecond=0)
        self.acknowledge(circular_id)
        row = self.session.scalars(select(CircularAcknowledgement)).one()
        self.assertLessEqual(before, row.acknowledged_at)
        self.assertLess((row.acknowledged_at - before).total_seconds(), 60)

    def test_second_click_keeps_one_row_and_first_time(self):
        circular_id = self.publish()
        with patch(NOW, return_value=datetime(2026, 11, 29, 6, 0)):
            self.assertTrue(self.acknowledge(circular_id))
        with patch(NOW, return_value=datetime(2026, 11, 30, 6, 0)):
            self.assertFalse(self.acknowledge(circular_id))
        row = self.session.scalars(select(CircularAcknowledgement)).one()
        self.assertEqual(row.acknowledged_at, datetime(2026, 11, 29, 6, 0))

    def test_database_rejects_a_duplicate_row(self):
        circular_id = self.publish()
        self.acknowledge(circular_id)
        self.session.add(
            CircularAcknowledgement(
                circular_id=circular_id,
                student_user_id=self.student.id,
                college_id=self.college.id,
                section_id=self.section_1.id,
                acknowledged_at=datetime(2026, 11, 29),
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()

    def test_each_student_acknowledges_separately(self):
        circular_id = self.publish()
        self.acknowledge(circular_id, self.student)
        self.assertIsNone(self.inbox(self.mate)[0]["acknowledged_at"])
        self.assertTrue(self.acknowledge(circular_id, self.mate))
        self.assertEqual(self.acknowledgement_count(), 2)

    def test_acknowledging_one_circular_leaves_others_pending(self):
        first = self.publish(title="First")
        self.publish(title="Second")
        self.acknowledge(first)
        done = {
            i["title"]: bool(i["acknowledged_at"]) for i in self.inbox(self.student)
        }
        self.assertEqual(done, {"First": True, "Second": False})

    def test_students_outside_the_target_are_refused(self):
        circular_id = self.publish()
        for user in (self.student_2, self.student_3, self.other_student):
            with self.subTest(email=user.email):
                with self.assertRaises(PermissionDeniedError):
                    self.acknowledge(circular_id, user)
        self.assertEqual(self.acknowledgement_count(), 0)

    def test_unknown_or_unsent_circular_is_refused(self):
        for circular_id in (99999, self.add_unsent_circular()):
            with self.assertRaises(PermissionDeniedError):
                self.acknowledge(circular_id)
        self.assertEqual(self.acknowledgement_count(), 0)

    def test_after_moving_section_the_old_circular_is_refused(self):
        circular_id = self.publish()
        self.move(self.student, self.section_2)
        with self.assertRaises(PermissionDeniedError):
            self.acknowledge(circular_id)

    def test_database_rejects_a_section_that_was_not_targeted(self):
        circular_id = self.publish()
        self.session.add(
            CircularAcknowledgement(
                circular_id=circular_id,
                student_user_id=self.student_2.id,
                college_id=self.college.id,
                section_id=self.section_2.id,
                acknowledged_at=datetime(2026, 11, 29),
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()

    def test_database_rejects_a_student_of_another_college(self):
        circular_id = self.publish()
        self.session.add(
            CircularAcknowledgement(
                circular_id=circular_id,
                student_user_id=self.other_student.id,
                college_id=self.college.id,
                section_id=self.section_1.id,
                acknowledged_at=datetime(2026, 11, 29),
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()


class StudentAccessTests(Case):
    def assert_denied(self, actor, circular_id):
        with self.assertRaises(PermissionDeniedError):
            list_student_circulars(self.session, actor)
        with self.assertRaises(PermissionDeniedError):
            acknowledge_circular(self.session, actor, circular_id)
        self.assertEqual(self.acknowledgement_count(), 0)

    def test_staff_are_denied(self):
        circular_id = self.publish()
        for user in (self.admin, self.faculty, self.other_admin):
            with self.subTest(email=user.email):
                self.assert_denied(self.current(user), circular_id)

    def test_not_logged_in_is_denied(self):
        self.assert_denied(None, self.publish())

    def test_deactivated_student_is_denied(self):
        circular_id = self.publish()
        actor = self.current(self.student)
        self.student.is_active = False
        self.session.commit()
        self.assert_denied(actor, circular_id)

    def test_faked_role_is_denied(self):
        circular_id = self.publish()
        actor = replace(self.current(self.faculty), role=UserRole.STUDENT)
        self.assert_denied(actor, circular_id)

    def test_faked_college_is_denied(self):
        circular_id = self.publish()
        actor = replace(self.current(self.student), college_id=self.other_college.id)
        self.assert_denied(actor, circular_id)


class CorruptDataTests(Case):
    """The college filters must hold even if a wrong row reached the database."""

    def break_rules(self, statement, **values):
        """Write a row that the foreign keys would normally reject."""
        self.session.commit()
        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.execute(statement, values)
            connection.commit()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    def test_another_colleges_circular_never_reaches_the_inbox(self):
        circular_id = self.publish(self.other_faculty, sections=[self.other_section])
        self.break_rules(
            insert(CircularSection).values(
                circular_id=circular_id,
                section_id=self.section_1.id,
                college_id=self.other_college.id,
            )
        )
        self.assertEqual(self.inbox(self.student), [])
        with self.assertRaises(PermissionDeniedError):
            self.acknowledge(circular_id)

    def test_another_colleges_student_never_appears_in_status(self):
        circular_id = self.publish()
        self.break_rules(
            update(Student)
            .where(Student.user_id == self.other_student.id)
            .values(section_id=self.section_1.id)
        )
        self.assertEqual(
            self.rolls(self.status(circular_id)["pending"]), ["A001", "A004"]
        )


class FacultyStatusTests(Case):
    def test_lists_acknowledged_and_pending(self):
        circular_id = self.publish(sections=[self.section_1, self.section_3])
        with patch(NOW, return_value=datetime(2026, 11, 29, 6, 15)):
            self.acknowledge(circular_id, self.mate)

        status = self.status(circular_id)
        self.assertEqual(status["sections"], ["SEC-1", "SEC-3"])
        self.assertEqual(
            status["acknowledged"],
            [
                {
                    "Roll number": "A004",
                    "Name": "Mate Test",
                    "Section": "SEC-1",
                    "Acknowledged on": "29 Nov 2026, 11:45 AM IST",
                }
            ],
        )
        # Not the inactive student, SEC-2, or the other college.
        self.assertEqual(self.rolls(status["pending"]), ["A001", "A005"])

    def test_everyone_acknowledged(self):
        circular_id = self.publish()
        self.acknowledge(circular_id, self.student)
        self.acknowledge(circular_id, self.mate)
        status = self.status(circular_id)
        self.assertEqual(status["pending"], [])
        self.assertEqual(self.rolls(status["acknowledged"]), ["A001", "A004"])

    def test_one_circular_does_not_count_for_another(self):
        first = self.publish(title="First")
        second = self.publish(title="Second")
        self.acknowledge(first)
        self.assertEqual(self.status(second)["acknowledged"], [])
        self.assertEqual(self.rolls(self.status(second)["pending"]), ["A001", "A004"])

    def test_new_student_appears_as_pending(self):
        circular_id = self.publish()
        self.add_student(self.college, "new", self.section_1, "A009")
        self.session.commit()
        self.assertIn("A009", self.rolls(self.status(circular_id)["pending"]))

    def test_deactivated_student_keeps_acknowledgement(self):
        circular_id = self.publish()
        self.acknowledge(circular_id)
        self.student.is_active = False
        self.session.commit()
        status = self.status(circular_id)
        self.assertEqual(self.rolls(status["acknowledged"]), ["A001"])
        self.assertEqual(self.rolls(status["pending"]), ["A004"])

    def test_acknowledgement_stays_after_moving_section(self):
        circular_id = self.publish()
        self.acknowledge(circular_id)
        self.move(self.student, self.section_2)  # Not this faculty's section.
        row = self.status(circular_id)["acknowledged"][0]
        self.assertEqual((row["Roll number"], row["Section"]), ("A001", "SEC-1"))
        self.assertNotIn("A001", self.rolls(self.status(circular_id)["pending"]))

    def test_removed_assignment_hides_that_section(self):
        circular_id = self.publish(sections=[self.section_1, self.section_3])
        self.acknowledge(circular_id, self.student)
        self.session.execute(
            delete(FacultySection).where(
                FacultySection.faculty_user_id == self.faculty.id,
                FacultySection.section_id == self.section_1.id,
            )
        )
        self.session.commit()
        status = self.status(circular_id)
        self.assertEqual(status["sections"], ["SEC-3"])
        self.assertEqual(status["acknowledged"], [])
        self.assertEqual(self.rolls(status["pending"]), ["A005"])
        # Hiding is not deleting.
        self.assertEqual(self.acknowledgement_count(), 1)

    def test_unsent_circular_has_no_students(self):
        status = self.status(self.add_unsent_circular())
        self.assertEqual(status, {"sections": [], "acknowledged": [], "pending": []})

    def test_only_the_owner_can_view(self):
        circular_id = self.publish()
        for user in (
            self.faculty_2,
            self.other_faculty,
            self.admin,
            self.other_admin,
            self.student,
        ):
            with self.subTest(email=user.email, college=user.college_id):
                with self.assertRaises(PermissionDeniedError):
                    self.status(circular_id, user)

    def test_not_logged_in_and_faked_details_are_denied(self):
        circular_id = self.publish()
        actors = [
            None,
            replace(self.current(self.student), role=UserRole.FACULTY),
            replace(self.current(self.faculty), college_id=self.other_college.id),
        ]
        for actor in actors:
            with self.assertRaises(PermissionDeniedError):
                get_acknowledgement_status(self.session, actor, circular_id)


if __name__ == "__main__":
    unittest.main()
