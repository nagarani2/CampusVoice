"""Local WhatsApp simulation; no Meta API or external delivery."""
import re
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from app.auth import CurrentUser, PermissionDeniedError, require_role
from app.models import (Circular, CircularSection, Student, User, UserRole,
                        CircularReminder, WhatsAppNotification, WhatsAppRegistration)
from app.time_utils import utc_now

def register_number(session: Session, actor: CurrentUser, number: str, consent: bool) -> None:
    student = require_role(session, actor, UserRole.STUDENT)
    number = number.strip()
    if consent and not re.fullmatch(r"\+?[1-9]\d{7,14}", number):
        raise ValueError("Enter a valid international phone number (8–15 digits).")
    row = session.get(WhatsAppRegistration, student.user_id)
    if row is None:
        if not consent:
            raise ValueError("Consent is required to register for notifications.")
        session.add(WhatsAppRegistration(student_user_id=student.user_id, college_id=student.college_id, phone_number=number, consent=True))
    else:
        row.phone_number, row.consent, row.updated_at = number or row.phone_number, consent, utc_now()

def get_registration(session: Session, actor: CurrentUser) -> dict | None:
    student = require_role(session, actor, UserRole.STUDENT)
    row = session.get(WhatsAppRegistration, student.user_id)
    return {"phone_number": row.phone_number, "consent": row.consent} if row else None

def send_notifications(session: Session, actor: CurrentUser, circular_id: int, simulate_failure: bool = False) -> int:
    faculty = require_role(session, actor, UserRole.FACULTY)
    circular = session.scalar(select(Circular).where(Circular.id == circular_id, Circular.college_id == faculty.college_id, Circular.faculty_user_id == faculty.user_id, Circular.status == "approved"))
    if circular is None:
        raise PermissionDeniedError("You cannot send notifications for this circular.")
    rows = session.execute(select(Student.user_id).join(CircularSection, (CircularSection.section_id == Student.section_id) & (CircularSection.college_id == Student.college_id)).join(User, (User.id == Student.user_id) & (User.college_id == Student.college_id)).join(WhatsAppRegistration, (WhatsAppRegistration.student_user_id == Student.user_id) & (WhatsAppRegistration.college_id == Student.college_id)).where(Student.college_id == faculty.college_id, CircularSection.circular_id == circular_id, User.is_active.is_(True), WhatsAppRegistration.consent.is_(True))).scalars().all()
    count = 0
    for user_id in rows:
        result = session.execute(insert(WhatsAppNotification).values(college_id=faculty.college_id, circular_id=circular_id, student_user_id=user_id, status="failed" if simulate_failure and count == 0 else "sent", attempts=1, last_attempt_at=utc_now()).on_conflict_do_nothing(index_elements=["circular_id", "student_user_id"]))
        count += result.rowcount == 1
    return count

def list_notifications(session: Session, actor: CurrentUser, circular_id: int) -> list[dict]:
    faculty = require_role(session, actor, UserRole.FACULTY)
    own = session.scalar(select(Circular.id).where(Circular.id == circular_id, Circular.college_id == faculty.college_id, Circular.faculty_user_id == faculty.user_id))
    if own is None:
        raise PermissionDeniedError("You cannot view this circular.")
    rows = session.execute(select(WhatsAppNotification, User.full_name).join(User, (User.id == WhatsAppNotification.student_user_id) & (User.college_id == WhatsAppNotification.college_id)).where(WhatsAppNotification.college_id == faculty.college_id, WhatsAppNotification.circular_id == circular_id).order_by(User.full_name)).all()
    return [{"id": item.id, "Student": name, "Status": item.status, "Attempts": item.attempts} for item, name in rows]

def retry_notification(session: Session, actor: CurrentUser, notification_id: int) -> None:
    faculty = require_role(session, actor, UserRole.FACULTY)
    item = session.get(WhatsAppNotification, notification_id)
    if item is None or item.college_id != faculty.college_id or item.status != "failed":
        raise PermissionDeniedError("This notification cannot be retried.")
    item.status, item.attempts, item.last_attempt_at = "sent", item.attempts + 1, utc_now()


def deliver_reminder_whatsapp(
    session: Session, reminder: CircularReminder, simulate_failure: bool = False
) -> None:
    """Use M5 registration/consent for a local-only reminder delivery."""
    registration = session.get(WhatsAppRegistration, reminder.student_user_id)
    if registration is None or not registration.consent:
        reminder.whatsapp_status = "skipped"
        return
    reminder.whatsapp_attempts += 1
    reminder.whatsapp_last_attempt_at = utc_now()
    reminder.whatsapp_status = "failed" if simulate_failure else "sent"
