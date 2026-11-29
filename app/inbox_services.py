"""The student inbox, acknowledgements and the faculty status view.

Every public function checks the role first. The college, the student and the
section always come from the database, never from the screen.
"""

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.auth import CurrentUser, PermissionDeniedError, require_role
from app.dashboard_services import get_faculty_sections
from app.models import (
    Circular,
    CircularAcknowledgement,
    CircularSection,
    CircularStatus,
    Section,
    Student,
    User,
    UserRole,
)
from app.time_utils import show_time, utc_now


def _student_record(session: Session, user: CurrentUser) -> Student | None:
    return session.scalar(
        select(Student).where(
            Student.college_id == user.college_id,
            Student.user_id == user.user_id,
        )
    )


def _circulars_for_section(college_id: int, section_id: int):
    """Query for the approved circulars that were sent to one section."""
    return (
        select(Circular)
        .join(
            CircularSection,
            (CircularSection.circular_id == Circular.id)
            & (CircularSection.college_id == Circular.college_id),
        )
        .where(
            Circular.college_id == college_id,
            Circular.status == CircularStatus.APPROVED,
            CircularSection.section_id == section_id,
        )
    )


def list_student_circulars(session: Session, actor: CurrentUser) -> list[dict]:
    """Student only: circulars for the student's own section, newest first."""
    user = require_role(session, actor, UserRole.STUDENT)
    student = _student_record(session, user)
    if student is None:
        return []

    circulars = session.scalars(
        _circulars_for_section(user.college_id, student.section_id).order_by(
            Circular.uploaded_at.desc(), Circular.id.desc()
        )
    ).all()
    acknowledged = dict(
        session.execute(
            select(
                CircularAcknowledgement.circular_id,
                CircularAcknowledgement.acknowledged_at,
            ).where(
                CircularAcknowledgement.college_id == user.college_id,
                CircularAcknowledgement.student_user_id == user.user_id,
            )
        ).all()
    )
    return [
        {
            "id": item.id,
            "title": item.title,
            "uploaded_at": show_time(item.uploaded_at),
            "important_dates": item.important_dates,
            "student_actions": item.student_actions,
            "summary_en": item.summary_en,
            "summary_te": item.summary_te,
            # None means "not acknowledged yet".
            "acknowledged_at": (
                show_time(acknowledged[item.id]) if item.id in acknowledged else None
            ),
        }
        for item in circulars
    ]


def acknowledge_circular(
    session: Session, actor: CurrentUser, circular_id: int
) -> bool:
    """Student only: record that the student has seen a circular.

    Return True if it was recorded now, or False if it already was. The first
    date and time are kept. The caller commits.
    """
    user = require_role(session, actor, UserRole.STUDENT)
    student = _student_record(session, user)
    circular = None
    if student is not None:
        circular = session.scalar(
            _circulars_for_section(user.college_id, student.section_id).where(
                Circular.id == circular_id
            )
        )
    if circular is None:
        raise PermissionDeniedError("You cannot acknowledge this circular.")

    # "On conflict do nothing" also covers two clicks at the same moment.
    statement = (
        insert(CircularAcknowledgement)
        .values(
            circular_id=circular.id,
            student_user_id=user.user_id,
            college_id=user.college_id,
            section_id=student.section_id,
            acknowledged_at=utc_now(),
        )
        .on_conflict_do_nothing(index_elements=["circular_id", "student_user_id"])
    )
    return session.execute(statement).rowcount == 1


def get_acknowledgement_status(
    session: Session, actor: CurrentUser, circular_id: int
) -> dict:
    """Faculty only: who has and has not acknowledged an own circular.

    Only students of sections that the circular was sent to AND that are still
    assigned to this faculty member are listed. Pending students are active
    students without an acknowledgement. Acknowledgements stay listed even if
    the student later changes section or is deactivated.
    """
    faculty = require_role(session, actor, UserRole.FACULTY)
    own = session.scalar(
        select(Circular.id).where(
            Circular.id == circular_id,
            Circular.college_id == faculty.college_id,
            Circular.faculty_user_id == faculty.user_id,
            Circular.status == CircularStatus.APPROVED,
        )
    )
    if own is None:
        raise PermissionDeniedError("You cannot view this circular.")

    targets = set(
        session.scalars(
            select(CircularSection.section_id).where(
                CircularSection.college_id == faculty.college_id,
                CircularSection.circular_id == circular_id,
            )
        )
    )
    names = {
        section["id"]: section["name"]
        for section in get_faculty_sections(session, faculty)
        if section["id"] in targets
    }

    # Every student of the college, with their acknowledgement if there is one.
    rows = session.execute(
        select(
            Student.roll_number,
            Student.section_id,
            User.full_name,
            User.is_active,
            CircularAcknowledgement.section_id,
            CircularAcknowledgement.acknowledged_at,
        )
        .join(
            User,
            (User.id == Student.user_id) & (User.college_id == Student.college_id),
        )
        .outerjoin(
            CircularAcknowledgement,
            (CircularAcknowledgement.student_user_id == Student.user_id)
            & (CircularAcknowledgement.college_id == Student.college_id)
            & (CircularAcknowledgement.circular_id == circular_id),
        )
        .where(
            Student.college_id == faculty.college_id,
            User.role == UserRole.STUDENT,
        )
        .join(
            Section,
            (Section.id == Student.section_id)
            & (Section.college_id == Student.college_id),
        )
        .order_by(Section.name, Student.roll_number)
    ).all()

    acknowledged, pending = [], []
    for roll, section_id, name, is_active, ack_section_id, ack_time in rows:
        if ack_time is not None:
            # Prefer the section recorded when the student acknowledged.
            shown = ack_section_id if ack_section_id in names else section_id
            if shown in names:
                acknowledged.append(
                    {
                        "Roll number": roll,
                        "Name": name,
                        "Section": names[shown],
                        "Acknowledged on": show_time(ack_time),
                    }
                )
        elif is_active and section_id in names:
            pending.append(
                {"Roll number": roll, "Name": name, "Section": names[section_id]}
            )

    return {
        "sections": sorted(names.values()),
        "acknowledged": acknowledged,
        "pending": pending,
    }
