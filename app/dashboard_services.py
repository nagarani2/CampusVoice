"""Read-only data for the dashboards.

Every public function first checks the role, then filters by the college_id
that came from the database.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, PermissionDeniedError, require_role
from app.models import FacultySection, Section, Student, User, UserRole


def _faculty_names(session: Session, college_id: int, section_id: int) -> str:
    """Return the names of the active faculty teaching one section."""
    names = session.scalars(
        select(User.full_name)
        .join(
            FacultySection,
            (FacultySection.faculty_user_id == User.id)
            & (FacultySection.college_id == User.college_id),
        )
        .where(
            FacultySection.college_id == college_id,
            FacultySection.section_id == section_id,
            User.role == UserRole.FACULTY,
            User.is_active.is_(True),
        )
        .order_by(User.full_name)
    ).all()
    return ", ".join(names) or "Not assigned"


def get_admin_overview(session: Session, actor: CurrentUser) -> dict:
    """Admin only: totals and a summary of each section."""
    admin = require_role(session, actor, UserRole.ADMIN)

    role_counts = dict(
        session.execute(
            select(User.role, func.count())
            .where(User.college_id == admin.college_id)
            .group_by(User.role)
        ).all()
    )
    sections = session.scalars(
        select(Section)
        .where(Section.college_id == admin.college_id)
        .order_by(Section.name)
    ).all()

    section_rows = []
    for section in sections:
        student_count = session.scalar(
            select(func.count())
            .select_from(Student)
            .where(
                Student.college_id == admin.college_id,
                Student.section_id == section.id,
            )
        )
        section_rows.append(
            {
                "Section": section.name,
                "Students": student_count,
                "Faculty": _faculty_names(session, admin.college_id, section.id),
            }
        )

    return {
        "student_count": role_counts.get(UserRole.STUDENT, 0),
        "faculty_count": role_counts.get(UserRole.FACULTY, 0),
        "section_count": len(sections),
        "sections": section_rows,
    }


def list_college_users(session: Session, actor: CurrentUser) -> list[dict]:
    """Admin only: users of the admin's own college, without password hashes."""
    admin = require_role(session, actor, UserRole.ADMIN)
    users = session.scalars(
        select(User)
        .where(User.college_id == admin.college_id)
        .order_by(User.role, User.full_name)
    ).all()
    return [
        {
            "Name": user.full_name,
            "Email": user.email,
            "Role": user.role.value,
            "Active": user.is_active,
        }
        for user in users
    ]


def get_faculty_sections(session: Session, actor: CurrentUser) -> list[dict]:
    """Faculty only: the sections assigned to this faculty member."""
    faculty = require_role(session, actor, UserRole.FACULTY)
    sections = session.scalars(
        select(Section)
        .join(
            FacultySection,
            (FacultySection.section_id == Section.id)
            & (FacultySection.college_id == Section.college_id),
        )
        .where(
            Section.college_id == faculty.college_id,
            FacultySection.faculty_user_id == faculty.user_id,
        )
        .order_by(Section.name)
    ).all()
    return [{"id": section.id, "name": section.name} for section in sections]


def get_section_students(
    session: Session, actor: CurrentUser, section_id: int
) -> list[dict]:
    """Admins see any section of their college; faculty only assigned ones."""
    user = require_role(session, actor, UserRole.ADMIN, UserRole.FACULTY)

    section = session.scalar(
        select(Section).where(
            Section.id == section_id, Section.college_id == user.college_id
        )
    )
    if section is None:
        raise PermissionDeniedError("You cannot view this section.")

    if user.role == UserRole.FACULTY:
        allowed_ids = [item["id"] for item in get_faculty_sections(session, user)]
        if section_id not in allowed_ids:
            raise PermissionDeniedError("You cannot view this section.")

    rows = session.execute(
        select(Student.roll_number, User.full_name, User.email)
        .join(
            User,
            (User.id == Student.user_id) & (User.college_id == Student.college_id),
        )
        .where(
            Student.college_id == user.college_id,
            Student.section_id == section_id,
            User.role == UserRole.STUDENT,
            User.is_active.is_(True),
        )
        .order_by(Student.roll_number)
    ).all()
    return [
        {"Roll number": roll, "Name": name, "Email": email}
        for roll, name, email in rows
    ]


def get_student_profile(session: Session, actor: CurrentUser) -> dict | None:
    """Student only: the student's own record.

    There is no student_id argument, so one student cannot ask for another.
    """
    user = require_role(session, actor, UserRole.STUDENT)
    row = session.execute(
        select(Student.roll_number, Section.id, Section.name)
        .join(
            Section,
            (Section.id == Student.section_id)
            & (Section.college_id == Student.college_id),
        )
        .where(
            Student.college_id == user.college_id,
            Student.user_id == user.user_id,
        )
    ).first()
    if row is None:
        return None

    roll_number, section_id, section_name = row
    return {
        "roll_number": roll_number,
        "section_name": section_name,
        "faculty": _faculty_names(session, user.college_id, section_id),
    }
