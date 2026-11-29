"""Voice helpers that pass recognized questions through the M7 service."""
from sqlalchemy.orm import Session

from app.ai_service import transcribe_voice_question
from app.auth import CurrentUser, require_role
from app.models import UserRole
from app.question_services import submit_question


def ask_by_voice(
    session: Session,
    actor: CurrentUser,
    audio: bytes,
    language: str,
    submission_key: str,
    mime_type: str = "audio/wav",
) -> tuple[str, dict]:
    """Authenticate first, transcribe, then use existing grounded Q&A access checks."""
    require_role(session, actor, UserRole.STUDENT)
    transcript = transcribe_voice_question(audio, language, mime_type)
    result = submit_question(
        session,
        actor,
        transcript.transcript,
        submission_key,
        retrieval_question=transcript.english_search_query,
    )
    return transcript.transcript, result
