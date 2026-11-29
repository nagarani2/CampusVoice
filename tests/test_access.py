"""Tests for role checks and college scoping in the service functions."""

import unittest
from dataclasses import replace

from app.auth import PermissionDeniedError
from app.dashboard_services import (
    get_admin_overview,
    get_faculty_sections,
    get_section_students,
    get_student_profile,
    list_college_users,
)
from app.models import UserRole
from tests.helpers import DatabaseTestCase


class AccessTests(DatabaseTestCase):
    def assert_denied(self, function, *arguments):
        with self.assertRaises(PermissionDeniedError):
            function(self.session, *arguments)

    def test_admin_sees_only_own_college(self):
        overview = get_admin_overview(self.session, self.current(self.admin))
        self.assertEqual(overview["student_count"], 3)
        self.assertEqual(overview["faculty_count"], 1)
        self.assertEqual(overview["section_count"], 2)

        users = list_college_users(self.session, self.current(self.other_admin))
        self.assertEqual(len(users), 1)

    def test_only_admin_can_use_admin_services(self):
        for user in (self.faculty, self.student):
            with self.subTest(email=user.email):
                self.assert_denied(get_admin_overview, self.current(user))
                self.assert_denied(list_college_users, self.current(user))

    def test_faculty_sees_only_assigned_section(self):
        faculty = self.current(self.faculty)
        sections = get_faculty_sections(self.session, faculty)
        self.assertEqual([s["id"] for s in sections], [self.section_1.id])

        students = get_section_students(self.session, faculty, self.section_1.id)
        # The inactive student is not listed.
        self.assertEqual([s["Roll number"] for s in students], ["A001"])

        self.assert_denied(get_section_students, faculty, self.section_2.id)

    def test_admin_can_view_any_own_section(self):
        students = get_section_students(
            self.session, self.current(self.admin), self.section_2.id
        )
        self.assertEqual([s["Roll number"] for s in students], ["A002"])

    def test_other_college_section_is_blocked(self):
        for user in (self.admin, self.faculty):
            with self.subTest(email=user.email):
                self.assert_denied(
                    get_section_students, self.current(user), self.other_section.id
                )

    def test_student_sees_own_profile_only(self):
        first = get_student_profile(self.session, self.current(self.student))
        second = get_student_profile(self.session, self.current(self.student_2))
        self.assertEqual(first["roll_number"], "A001")
        self.assertEqual(first["faculty"], "Faculty Test")
        self.assertEqual(second["roll_number"], "A002")
        self.assertEqual(second["faculty"], "Not assigned")

    def test_student_cannot_use_staff_services(self):
        student = self.current(self.student)
        self.assert_denied(get_faculty_sections, student)
        self.assert_denied(get_section_students, student, self.section_1.id)

    def test_staff_cannot_use_student_service(self):
        for user in (self.admin, self.faculty):
            with self.subTest(email=user.email):
                self.assert_denied(get_student_profile, self.current(user))

    def test_faked_role_is_ignored(self):
        fake = replace(self.current(self.student), role=UserRole.ADMIN)
        self.assert_denied(get_admin_overview, fake)

    def test_faked_college_is_rejected(self):
        fake = replace(self.current(self.admin), college_id=self.other_college.id)
        self.assert_denied(get_admin_overview, fake)

    def test_not_logged_in_is_rejected(self):
        self.assert_denied(get_admin_overview, None)

    def test_deactivated_user_is_rejected(self):
        admin = self.current(self.admin)
        self.admin.is_active = False
        self.session.commit()
        self.assert_denied(get_admin_overview, admin)


if __name__ == "__main__":
    unittest.main()
