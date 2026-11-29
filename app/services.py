"""Reusable functions that create records safely.

Each function needs a college_id and only looks inside that college.
These functions do not commit; the calling script controls the transaction.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FacultySection, Section, Student, User, UserRole
from app.schemas import StudentInput, UserInput
from app.security import hash_password


def create_user(
    session: Session,
    college_id: int,
    full_name: str,
    email: str,
    password: str,
    role: UserRole,
) -> User:
    """Validate and add one user."""
    data = UserInput(full_name=full_name, email=email)

    existing = session.scalar(
        select(User).where(User.college_id == college_id, User.email == data.email)
    )
    if existing:
        raise ValueError(f"Email {data.email} already exists in this college.")

    user = User(
        college_id=college_id,
        full_name=data.full_name,
        email=data.email,
        password_hash=hash_password(password),
        role=role,
    )
    session.add(user)
    session.flush()  # Sends the INSERT so that user.id gets a value.
    return user


def create_student(
    session: Session, college_id: int, data: StudentInput, password: str
) -> Student:
    """Add a student: one row in "users" and one row in "students"."""
    section = session.scalar(
        select(Section).where(
            Section.college_id == college_id, Section.name == data.section_name
        )
    )
    if section is None:
        raise ValueError(f"Section {data.section_name} does not exist.")

    existing = session.scalar(
        select(Student).where(
            Student.college_id == college_id,
            Student.roll_number == data.roll_number,
        )
    )
    if existing:
        raise ValueError(f"Roll number {data.roll_number} already exists.")

    user = create_user(
        session, college_id, data.full_name, data.email, password, UserRole.STUDENT
    )
    student = Student(
        college_id=college_id,
        user_id=user.id,
        section_id=section.id,
        roll_number=data.roll_number,
    )
    session.add(student)
    session.flush()
    return student


def assign_faculty(
    session: Session, college_id: int, faculty_user_id: int, section_id: int
) -> None:
    """Link a faculty member to a section of the same college."""
    faculty = session.scalar(
        select(User).where(User.college_id == college_id, User.id == faculty_user_id)
    )
    if faculty is None or faculty.role != UserRole.FACULTY:
        raise ValueError("The user is not a faculty member of this college.")

    section = session.scalar(
        select(Section).where(
            Section.college_id == college_id, Section.id == section_id
        )
    )
    if section is None:
        raise ValueError("The section does not belong to this college.")

    if session.get(FacultySection, (faculty_user_id, section_id)):
        raise ValueError("This faculty member is already assigned to the section.")

    session.add(
        FacultySection(
            college_id=college_id,
            faculty_user_id=faculty_user_id,
            section_id=section_id,
        )
    )
    session.flush()
