"""Builds a temporary in-memory database for each test.

The tests never write to data/campusvoice.db.
"""

import secrets
import unittest

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import CurrentUser, get_current_user
from app.database import Base, enable_foreign_keys
from app.models import College, FacultySection, Section, Student, User, UserRole
from app.security import hash_password

# Random passwords made at test time, so none are written in the code.
PASSWORD = secrets.token_urlsafe(12)
OTHER_PASSWORD = secrets.token_urlsafe(12)
# Hashing is slow on purpose, so do it once and reuse the results.
PASSWORD_HASH = hash_password(PASSWORD)
OTHER_PASSWORD_HASH = hash_password(OTHER_PASSWORD)


class DatabaseTestCase(unittest.TestCase):
    """Base class: two fictional colleges, ready before every test."""

    def setUp(self):
        # StaticPool keeps one connection, so the memory database survives.
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        event.listen(self.engine, "connect", enable_foreign_keys)
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.session.close)

        # College "AAA"
        self.college = self.add_college("AAA")
        self.section_1 = self.add_section(self.college, "SEC-1")
        self.section_2 = self.add_section(self.college, "SEC-2")
        self.admin = self.add_user(self.college, "admin", UserRole.ADMIN)
        self.faculty = self.add_user(self.college, "faculty", UserRole.FACULTY)
        self.session.add(
            FacultySection(
                college_id=self.college.id,
                faculty_user_id=self.faculty.id,
                section_id=self.section_1.id,
            )
        )
        self.student = self.add_student(self.college, "one", self.section_1, "A001")
        self.student_2 = self.add_student(self.college, "two", self.section_2, "A002")
        self.inactive = self.add_student(
            self.college, "inactive", self.section_1, "A003", is_active=False
        )

        # College "BBB" reuses an email, with a different password.
        self.other_college = self.add_college("BBB")
        self.other_section = self.add_section(self.other_college, "SEC-1")
        self.other_admin = self.add_user(
            self.other_college, "admin", UserRole.ADMIN, OTHER_PASSWORD_HASH
        )
        self.session.commit()

    def add_college(self, code):
        college = College(name=f"Test College {code}", code=code)
        self.session.add(college)
        self.session.flush()
        return college

    def add_section(self, college, name):
        section = Section(college_id=college.id, name=name)
        self.session.add(section)
        self.session.flush()
        return section

    def add_user(
        self, college, name, role, password_hash=PASSWORD_HASH, is_active=True
    ):
        user = User(
            college_id=college.id,
            full_name=f"{name.title()} Test",
            email=f"{name}@example.edu",
            password_hash=password_hash,
            role=role,
            is_active=is_active,
        )
        self.session.add(user)
        self.session.flush()
        return user

    def add_student(self, college, name, section, roll_number, is_active=True):
        user = self.add_user(college, name, UserRole.STUDENT, is_active=is_active)
        self.session.add(
            Student(
                college_id=college.id,
                user_id=user.id,
                section_id=section.id,
                roll_number=roll_number,
            )
        )
        self.session.flush()
        return user

    def current(self, user) -> CurrentUser:
        """Turn a database user into the object the services expect."""
        return get_current_user(self.session, user.id, user.college_id)
