"""Section-scoped, citation-grounded student circular Q&A."""
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.ai_service import AIExtractionError, answer_question
from app.auth import CurrentUser, PermissionDeniedError, require_role
from app.models import (
    Circular,
    CircularSection,
    CircularSourcePage,
    CircularStatus,
    FacultySection,
    Student,
    StudentQuestion,
    User,
    UserRole,
)
from app.time_utils import utc_now

NO_EVIDENCE_ANSWER = "That information is not available in the approved circulars for your section. I’ve saved your question for faculty review."
ANSWER_ERROR = "I couldn't prepare an answer right now. Your question is saved for faculty review."
_STOP_WORDS = {
    "a", "about", "am", "an", "and", "are", "as", "at", "be", "before",
    "by", "can", "do", "for", "from", "how", "i", "in", "is", "it", "me",
    "my", "of", "on", "or", "please", "the", "there", "this", "to", "we",
    "what", "when", "where", "which", "who", "will", "with", "would",
}


def _terms(text: str) -> set[str]:
    return {
        token.casefold()
        for token in re.findall(r"[\w-]+", text, flags=re.UNICODE)
        if len(token) > 1 and token.casefold() not in _STOP_WORDS
    }


def _retrieved_evidence(session: Session, college_id: int, section_id: int, question: str) -> list[dict]:
    circulars = session.execute(
        select(Circular)
        .join(CircularSection, (CircularSection.circular_id == Circular.id) & (CircularSection.college_id == Circular.college_id))
        .where(
            Circular.college_id == college_id,
            Circular.status == CircularStatus.APPROVED,
            CircularSection.section_id == section_id,
        )
        .order_by(Circular.approved_at.desc(), Circular.id.desc())
    ).scalars().all()
    if not circulars:
        return []
    ids = [item.id for item in circulars]
    pages = session.execute(
        select(CircularSourcePage).where(
            CircularSourcePage.college_id == college_id,
            CircularSourcePage.circular_id.in_(ids),
        ).order_by(CircularSourcePage.circular_id, CircularSourcePage.page_number)
    ).scalars().all()
    pages_by_circular: dict[int, list[CircularSourcePage]] = {}
    for page in pages:
        pages_by_circular.setdefault(page.circular_id, []).append(page)

    query_terms = _terms(question)
    matches: list[tuple[int, dict]] = []
    for circular in circulars:
        page_rows = pages_by_circular.get(circular.id, [])
        if page_rows:
            chunks = [
                (page.text, page.page_number)
                for page in page_rows
                if page.text and page.text.strip()
            ]
        else:
            # Older/manual circulars have no retained PDF text. Their approved
            # structured fields remain valid evidence, but no page is claimed.
            chunks = [
                (f"Title: {circular.title}", None),
                (f"Important dates and deadlines: {circular.important_dates}", None),
                (f"Required student actions: {circular.student_actions}", None),
                (f"Approved summary: {circular.summary_en}", None),
            ]
        for source_text, page_number in chunks:
            for excerpt in re.split(r"(?<=[.!?])\s+|\n+", source_text):
                excerpt = excerpt.strip()
                if not excerpt:
                    continue
                overlap = query_terms & _terms(excerpt)
                if overlap:
                    matches.append((len(overlap), {
                        "circular_id": circular.id,
                        "title": circular.title,
                        "page_number": page_number,
                        "excerpt": excerpt[:500],
                    }))
    matches.sort(key=lambda item: (-item[0], item[1]["circular_id"], item[1]["page_number"] or 0))
    return [item[1] for item in matches[:5]]


def submit_question(
    session: Session,
    actor: CurrentUser,
    question: str,
    submission_key: str | None = None,
    *,
    retrieval_question: str | None = None,
) -> dict:
    student = require_role(session, actor, UserRole.STUDENT)
    text = question.strip()
    if not text or len(text) > 1000:
        raise ValueError("Enter a question of 1 to 1000 characters.")
    student_record = session.scalar(
        select(Student).where(
            Student.college_id == student.college_id,
            Student.user_id == student.user_id,
        )
    )
    if student_record is None:
        raise PermissionDeniedError("Your student section could not be found.")
    key = (submission_key or str(uuid.uuid4())).strip()[:36]
    if not key:
        key = str(uuid.uuid4())
    existing = session.scalar(
        select(StudentQuestion).where(
            StudentQuestion.college_id == student.college_id,
            StudentQuestion.student_user_id == student.user_id,
            StudentQuestion.submission_key == key,
        )
    )
    if existing is not None:
        return _question_dict(existing)

    evidence = _retrieved_evidence(
        session, student.college_id, student_record.section_id,
        retrieval_question.strip() if retrieval_question and retrieval_question.strip() else text,
    )
    status, answer, sources = "unanswered", NO_EVIDENCE_ANSWER, evidence
    if evidence:
        try:
            generated = answer_question(text, evidence)
            if generated.answerable and generated.answer.strip():
                status, answer = "answered", generated.answer.strip()[:700]
            else:
                answer = NO_EVIDENCE_ANSWER
        except AIExtractionError:
            answer = ANSWER_ERROR

    session.execute(
        insert(StudentQuestion)
        .values(
            college_id=student.college_id,
            student_user_id=student.user_id,
            section_id=student_record.section_id,
            submission_key=key,
            question=text,
            answer=answer,
            sources=sources,
            status=status,
            submitted_at=datetime.now(UTC).replace(tzinfo=None),
        )
        .on_conflict_do_nothing(
            index_elements=["college_id", "student_user_id", "submission_key"]
        )
    )
    session.flush()
    row = session.scalar(
        select(StudentQuestion).where(
            StudentQuestion.college_id == student.college_id,
            StudentQuestion.student_user_id == student.user_id,
            StudentQuestion.submission_key == key,
        )
    )
    return _question_dict(row)


def _question_dict(row: StudentQuestion) -> dict:
    return {
        "id": row.id,
        "question": row.question,
        "answer": row.answer,
        "sources": row.sources or [],
        "status": row.status,
        "submitted_at": row.submitted_at,
    }


def list_student_questions(session: Session, actor: CurrentUser) -> list[dict]:
    student = require_role(session, actor, UserRole.STUDENT)
    rows = session.scalars(
        select(StudentQuestion)
        .where(
            StudentQuestion.college_id == student.college_id,
            StudentQuestion.student_user_id == student.user_id,
        )
        .order_by(StudentQuestion.submitted_at.desc(), StudentQuestion.id.desc())
    ).all()
    return [_question_dict(row) for row in rows]


def list_faculty_questions(session: Session, actor: CurrentUser) -> list[dict]:
    faculty = require_role(session, actor, UserRole.FACULTY)
    rows = session.execute(
        select(StudentQuestion, User.full_name)
        .join(User, (User.id == StudentQuestion.student_user_id) & (User.college_id == StudentQuestion.college_id))
        .join(FacultySection, (FacultySection.section_id == StudentQuestion.section_id) & (FacultySection.college_id == StudentQuestion.college_id))
        .where(
            StudentQuestion.college_id == faculty.college_id,
            FacultySection.faculty_user_id == faculty.user_id,
            StudentQuestion.status.in_(["unanswered", "reviewed", "resolved"]),
        )
        .order_by(StudentQuestion.submitted_at.desc())
    ).all()
    return [
        {**_question_dict(row), "student_name": name}
        for row, name in rows
    ]


def update_question_status(
    session: Session, actor: CurrentUser, question_id: int, status: str
) -> None:
    faculty = require_role(session, actor, UserRole.FACULTY)
    if status not in {"reviewed", "resolved"}:
        raise ValueError("Question status must be reviewed or resolved.")
    row = session.scalar(
        select(StudentQuestion)
        .join(FacultySection, (FacultySection.section_id == StudentQuestion.section_id) & (FacultySection.college_id == StudentQuestion.college_id))
        .where(
            StudentQuestion.id == question_id,
            StudentQuestion.college_id == faculty.college_id,
            FacultySection.faculty_user_id == faculty.user_id,
        )
    )
    if row is None:
        raise PermissionDeniedError("You cannot review this question.")
    row.status = status
    row.reviewed_at = utc_now()
