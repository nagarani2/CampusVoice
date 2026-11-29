"""Creating, approving and listing circulars.

Every public function checks that the user is an active faculty member and
works only inside that person's college.
"""

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_service import AIExtractionError, extract_circular_details
from app.auth import CurrentUser, PermissionDeniedError, require_role
from app.circular_schemas import LIMITS, CircularDetails, CircularInput
from app.dashboard_services import get_faculty_sections
from app.models import (
    Circular,
    CircularSourcePage,
    CircularSection,
    CircularStatus,
    ExtractionMethod,
    Section,
    UserRole,
)
from app.pdf_service import PdfExtractionError, check_upload, extract_pdf_text
from app.time_utils import show_time, utc_now


class DuplicateCircularError(ValueError):
    """This PDF was already approved in this college."""


class CircularValidationError(ValueError):
    """Some details are missing or too long, or no section was chosen."""


@dataclass
class CircularDraft:
    """An unsaved circular that the faculty member is still reviewing."""

    draft_id: str
    uploaded_at: datetime
    fields: dict[str, str] = field(default_factory=lambda: dict.fromkeys(LIMITS, ""))
    method: ExtractionMethod = ExtractionMethod.MANUAL
    filename: str | None = None
    file_sha256: str | None = None
    source_text: str = ""
    source_pages: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    # The sections whose students will see the circular.
    section_ids: list[int] = field(default_factory=list)


def _reject_duplicate(session: Session, college_id: int, file_sha256: str) -> None:
    existing = session.scalar(
        select(Circular.id).where(
            Circular.college_id == college_id,
            Circular.file_sha256 == file_sha256,
        )
    )
    if existing:
        raise DuplicateCircularError(
            "This PDF has already been approved in your college."
        )


def _fields_from_ai(details: CircularDetails) -> dict[str, str]:
    """Turn the AI reply into editable text that fits the length limits."""
    values = {
        "title": details.title,
        "target_audience": details.target_audience,
        "important_dates": "\n".join(
            f"{item.date}: {item.description}" for item in details.important_dates
        ),
        "student_actions": "\n".join(details.student_actions),
        "summary_en": details.summary_en,
        "summary_te": details.summary_te,
    }
    return {name: value.strip()[: LIMITS[name]] for name, value in values.items()}


def create_draft(
    session: Session,
    actor: CurrentUser,
    filename: str | None = None,
    data: bytes | None = None,
    use_ai: bool = False,
) -> CircularDraft:
    """Read the upload and prepare a draft. Nothing is saved to the database.

    If reading the PDF or calling Gemini fails, the draft is still returned,
    with a notice, so the details can be typed by hand.
    """
    faculty = require_role(session, actor, UserRole.FACULTY)
    draft = CircularDraft(draft_id=uuid.uuid4().hex, uploaded_at=utc_now())

    if data is None:
        if use_ai:
            raise ValueError("Choose a PDF file first.")
        return draft

    check_upload(filename or "", data)
    # Keep only the file name, never a folder path.
    draft.filename = filename.replace("\\", "/").split("/")[-1][-255:]
    draft.file_sha256 = hashlib.sha256(data).hexdigest()
    # Check before calling Gemini, so no API quota is wasted.
    _reject_duplicate(session, faculty.college_id, draft.file_sha256)

    try:
        pdf = extract_pdf_text(data)
    except PdfExtractionError as error:
        draft.notices.append(f"{error} Enter the details manually.")
        return draft

    draft.source_text = pdf.text
    draft.source_pages = pdf.pages or []
    if pdf.empty_pages:
        pages = ", ".join(str(number) for number in pdf.empty_pages)
        draft.notices.append(
            f"No text could be read from page(s) {pages}. Check them yourself."
        )
    if not use_ai:
        return draft

    try:
        details = extract_circular_details(pdf.text)
    except AIExtractionError as error:
        draft.notices.append(f"{error} Enter the details manually.")
        return draft

    draft.fields = _fields_from_ai(details)
    draft.method = ExtractionMethod.AI
    return draft


def _check_sections(
    session: Session, faculty: CurrentUser, section_ids: list[int]
) -> list[int]:
    """Allow only sections that are assigned to this faculty member."""
    chosen = sorted(set(section_ids))
    if not chosen:
        raise CircularValidationError("Choose at least one section.")
    allowed = {section["id"] for section in get_faculty_sections(session, faculty)}
    if not allowed.issuperset(chosen):
        raise PermissionDeniedError("You can send circulars only to your sections.")
    return chosen


def _add_targets(
    session: Session, college_id: int, circular_id: int, section_ids: list[int]
) -> None:
    session.add_all(
        CircularSection(
            college_id=college_id, circular_id=circular_id, section_id=section_id
        )
        for section_id in section_ids
    )
    session.flush()


def _section_names(session: Session, college_id: int, circular_id: int) -> list[str]:
    """Names of the sections one circular was sent to."""
    return list(
        session.scalars(
            select(Section.name)
            .join(
                CircularSection,
                (CircularSection.section_id == Section.id)
                & (CircularSection.college_id == Section.college_id),
            )
            .where(
                CircularSection.college_id == college_id,
                CircularSection.circular_id == circular_id,
            )
            .order_by(Section.name)
        )
    )


def approve_circular(session: Session, actor: CurrentUser, draft: CircularDraft) -> int:
    """Check the reviewed details and add the circular. The caller commits.

    The college and faculty IDs come from the logged-in user, never the form.
    """
    faculty = require_role(session, actor, UserRole.FACULTY)
    try:
        details = CircularInput(**draft.fields)
    except ValidationError as error:
        problems = [
            f"{item['loc'][0].replace('_', ' ').capitalize()}: {item['msg']}"
            for item in error.errors()
        ]
        raise CircularValidationError(". ".join(problems)) from None

    if draft.file_sha256:
        _reject_duplicate(session, faculty.college_id, draft.file_sha256)
    section_ids = _check_sections(session, faculty, draft.section_ids)

    circular = Circular(
        **details.model_dump(),
        college_id=faculty.college_id,
        faculty_user_id=faculty.user_id,
        original_filename=draft.filename,
        file_sha256=draft.file_sha256,
        extraction_method=draft.method,
        status=CircularStatus.APPROVED,
        uploaded_at=draft.uploaded_at,
        approved_at=utc_now(),
    )
    session.add(circular)
    try:
        session.flush()
    except IntegrityError:
        # Two people approved the same file at the same moment.
        session.rollback()
        if draft.file_sha256:
            _reject_duplicate(session, faculty.college_id, draft.file_sha256)
        raise
    _add_targets(session, faculty.college_id, circular.id, section_ids)
    session.add_all(
        CircularSourcePage(
            college_id=faculty.college_id,
            circular_id=circular.id,
            page_number=page_number,
            text=page_text,
        )
        for page_number, page_text in enumerate(draft.source_pages, start=1)
        if page_text.strip()
    )
    session.flush()
    return circular.id


def send_circular_to_sections(
    session: Session, actor: CurrentUser, circular_id: int, section_ids: list[int]
) -> None:
    """Choose sections for an own circular that has none yet. The caller commits.

    This is for circulars approved before Milestone 4. Once a circular has been
    sent, its sections cannot be changed.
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
        raise PermissionDeniedError("You cannot change this circular.")
    if _section_names(session, faculty.college_id, circular_id):
        raise CircularValidationError("This circular has already been sent.")
    chosen = _check_sections(session, faculty, section_ids)
    _add_targets(session, faculty.college_id, circular_id, chosen)


def list_my_circulars(session: Session, actor: CurrentUser) -> list[dict]:
    """Return the faculty member's own circulars, newest first."""
    faculty = require_role(session, actor, UserRole.FACULTY)
    circulars = session.scalars(
        select(Circular)
        .where(
            Circular.college_id == faculty.college_id,
            Circular.faculty_user_id == faculty.user_id,
        )
        .order_by(Circular.approved_at.desc(), Circular.id.desc())
    ).all()
    return [
        {
            "id": item.id,
            "title": item.title,
            "target_audience": item.target_audience,
            "important_dates": item.important_dates,
            "student_actions": item.student_actions,
            "summary_en": item.summary_en,
            "summary_te": item.summary_te,
            "filename": item.original_filename,
            "method": item.extraction_method,
            "status": item.status,
            "uploaded_at": show_time(item.uploaded_at),
            "approved_at": show_time(item.approved_at),
            "sections": _section_names(session, faculty.college_id, item.id),
        }
        for item in circulars
    ]
