"""Due date reminder generation and history for Milestone 6."""
import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.auth import CurrentUser, PermissionDeniedError, require_role
from app.models import (
    Circular,
    CircularReminder,
    CircularSection,
    Student,
    User,
    UserRole,
)
from app.time_utils import utc_now
from app.whatsapp_services import deliver_reminder_whatsapp

_DATE_LINE = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})(?:\s*:.*)?\s*$")
REMINDER_LEAD_DAYS = (3, 1)


def _iso_deadlines(value: str) -> list[date]:
    """Read only explicit ISO calendar dates from existing circular text."""
    dates = []
    for line in value.splitlines():
        match = _DATE_LINE.fullmatch(line)
        if match:
            try:
                dates.append(date.fromisoformat(match.group(1)))
            except ValueError:
                continue
    return dates


def run_due_reminders(
    session: Session,
    today: date | None = None,
    *,
    simulate_whatsapp_failure: bool = False,
) -> int:
    """Create reminders due today. Caller owns the transaction and commits.

    The task is intentionally deterministic and safe to run more than once.
    It handles approved circulars only, and recipients must be active students
    in one of the circular's selected sections.
    """
    today = today or date.today()
    circulars = session.scalars(
        select(Circular).where(Circular.status == "approved")
    ).all()
    created = 0
    for circular in circulars:
        due = [
            (deadline, days)
            for deadline in _iso_deadlines(circular.important_dates or "")
            for days in REMINDER_LEAD_DAYS
            if deadline - timedelta(days=days) == today
        ]
        if not due:
            continue
        section_ids = session.scalars(
            select(CircularSection.section_id).where(
                CircularSection.college_id == circular.college_id,
                CircularSection.circular_id == circular.id,
            )
        ).all()
        if not section_ids:
            continue
        student_ids = session.scalars(
            select(Student.user_id)
            .join(User, (User.id == Student.user_id) & (User.college_id == Student.college_id))
            .where(
                Student.college_id == circular.college_id,
                Student.section_id.in_(section_ids),
                User.is_active.is_(True),
                User.role == UserRole.STUDENT,
            )
        ).all()
        for deadline, days in due:
            for student_id in student_ids:
                now = utc_now()
                result = session.execute(
                    insert(CircularReminder)
                    .values(
                        college_id=circular.college_id,
                        circular_id=circular.id,
                        student_user_id=student_id,
                        deadline_date=deadline.isoformat(),
                        days_before=days,
                        in_app_status="sent",
                        in_app_attempts=1,
                        in_app_last_attempt_at=now,
                        whatsapp_status="skipped",
                        whatsapp_attempts=0,
                    )
                    .on_conflict_do_nothing(
                        index_elements=[
                            "circular_id", "student_user_id", "deadline_date", "days_before"
                        ]
                    )
                )
                if result.rowcount != 1:
                    continue
                created += 1
                reminder = session.scalar(
                    select(CircularReminder).where(
                        CircularReminder.circular_id == circular.id,
                        CircularReminder.student_user_id == student_id,
                        CircularReminder.deadline_date == deadline.isoformat(),
                        CircularReminder.days_before == days,
                    )
                )
                deliver_reminder_whatsapp(
                    session, reminder, simulate_failure=simulate_whatsapp_failure
                )
    return created


def list_student_reminders(session: Session, actor: CurrentUser) -> list[dict]:
    student = require_role(session, actor, UserRole.STUDENT)
    rows = session.execute(
        select(CircularReminder, Circular.title)
        .join(Circular, (Circular.id == CircularReminder.circular_id) & (Circular.college_id == CircularReminder.college_id))
        .where(
            CircularReminder.college_id == student.college_id,
            CircularReminder.student_user_id == student.user_id,
        )
        .order_by(CircularReminder.deadline_date, CircularReminder.days_before.desc())
    ).all()
    return [
        {
            "Circular": title,
            "Deadline": reminder.deadline_date,
            "Reminder": f"{reminder.days_before} day(s) before",
            "In-app": reminder.in_app_status,
            "WhatsApp simulation": reminder.whatsapp_status,
        }
        for reminder, title in rows
    ]


def list_faculty_reminders(
    session: Session, actor: CurrentUser, circular_id: int | None = None
) -> list[dict]:
    faculty = require_role(session, actor, UserRole.FACULTY)
    query = (
        select(CircularReminder, Circular.title, User.full_name)
        .join(Circular, (Circular.id == CircularReminder.circular_id) & (Circular.college_id == CircularReminder.college_id))
        .join(User, (User.id == CircularReminder.student_user_id) & (User.college_id == CircularReminder.college_id))
        .where(
            CircularReminder.college_id == faculty.college_id,
            Circular.faculty_user_id == faculty.user_id,
        )
    )
    if circular_id is not None:
        query = query.where(CircularReminder.circular_id == circular_id)
    rows = session.execute(query.order_by(CircularReminder.deadline_date, CircularReminder.days_before.desc(), User.full_name)).all()
    return [
        {
            "id": reminder.id,
            "Circular": title,
            "Student": name,
            "Deadline": reminder.deadline_date,
            "Reminder": f"{reminder.days_before} day(s) before",
            "In-app": reminder.in_app_status,
            "In-app attempts": reminder.in_app_attempts,
            "WhatsApp": reminder.whatsapp_status,
            "WhatsApp attempts": reminder.whatsapp_attempts,
        }
        for reminder, title, name in rows
    ]


def retry_reminder(
    session: Session, actor: CurrentUser, reminder_id: int, channel: str
) -> None:
    faculty = require_role(session, actor, UserRole.FACULTY)
    reminder = session.get(CircularReminder, reminder_id)
    if reminder is None or reminder.college_id != faculty.college_id:
        raise PermissionDeniedError("You cannot retry this reminder.")
    circular = session.scalar(
        select(Circular.id).where(
            Circular.id == reminder.circular_id,
            Circular.college_id == faculty.college_id,
            Circular.faculty_user_id == faculty.user_id,
        )
    )
    if circular is None:
        raise PermissionDeniedError("You cannot retry this reminder.")
    if channel == "whatsapp" and reminder.whatsapp_status == "failed":
        deliver_reminder_whatsapp(session, reminder)
    elif channel == "in_app" and reminder.in_app_status == "failed":
        reminder.in_app_status = "sent"
        reminder.in_app_attempts += 1
        reminder.in_app_last_attempt_at = utc_now()
    else:
        raise ValueError("This reminder channel is not failed and cannot be retried.")
