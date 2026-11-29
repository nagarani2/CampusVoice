"""One dashboard for each role. All data comes from the service functions."""

import logging
import uuid

import streamlit as st
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.dashboard_services import (
    get_admin_overview,
    get_faculty_sections,
    get_section_students,
    get_student_profile,
    list_college_users,
)
from ui.inbox import show_student_inbox
from app.whatsapp_services import get_registration, register_number
from app.reminder_services import list_student_reminders
from app.question_services import list_student_questions, submit_question
from app.ai_service import AIExtractionError, synthesize_speech
from app.auth import PermissionDeniedError
from app.voice_service import ask_by_voice

COMING_SOON = "Circulars will appear here in a later milestone."


def show_admin_dashboard(session: Session, user: CurrentUser) -> None:
    st.title("Admin dashboard")
    overview = get_admin_overview(session, user)

    first, second, third = st.columns(3)
    first.metric("Students", overview["student_count"])
    second.metric("Faculty", overview["faculty_count"])
    third.metric("Sections", overview["section_count"])

    sections_tab, users_tab = st.tabs(["Sections", "Users"])
    with sections_tab:
        if overview["sections"]:
            st.dataframe(overview["sections"], hide_index=True)
        else:
            st.info("No sections yet.")
    with users_tab:
        st.dataframe(list_college_users(session, user), hide_index=True)

    st.info(COMING_SOON)


def show_faculty_dashboard(session: Session, user: CurrentUser) -> None:
    st.title("Faculty dashboard")
    sections = get_faculty_sections(session, user)

    if not sections:
        st.warning("No sections are assigned to you yet.")
        return

    names = {section["id"]: section["name"] for section in sections}
    section_id = st.selectbox("Your section", list(names), format_func=names.get)

    students = get_section_students(session, user, section_id)
    st.subheader(f"Students ({len(students)})")
    if students:
        st.dataframe(students, hide_index=True)
    else:
        st.info("This section has no active students.")

    st.info("To add a circular, choose Upload circular in the sidebar.")


def show_student_dashboard(session: Session, user: CurrentUser) -> None:
    st.title("Student dashboard")
    profile = get_student_profile(session, user)

    if profile is None:
        st.warning("Your student record is missing. Contact your administrator.")
        return

    with st.container(border=True):
        st.subheader("My details")
        # st.text shows database values as plain text (no Markdown).
        st.text(f"Name: {user.full_name}")
        st.text(f"Roll number: {profile['roll_number']}")
        st.text(f"Section: {profile['section_name']}")
        st.text(f"Faculty: {profile['faculty']}")

    show_student_inbox(session, user)
    reminders = list_student_reminders(session, user)
    st.subheader("Deadline reminders")
    if reminders:
        st.dataframe(reminders, hide_index=True)
    else:
        st.info("No deadline reminders yet.")
    st.subheader("WhatsApp notifications (simulation)")
    st.caption("Optional. CampusVoice simulates delivery and does not contact WhatsApp or Meta.")
    registration = get_registration(session, user)
    with st.form("whatsapp_registration"):
        number = st.text_input("WhatsApp number (international format)", value=registration["phone_number"] if registration else "", placeholder="+919876543210")
        consent = st.checkbox("I consent to receive simulated circular notifications", value=bool(registration and registration["consent"]))
        submitted = st.form_submit_button("Save registration")
    if submitted:
        try:
            register_number(session, user, number, consent)
            session.commit()
            st.success("Number and consent saved.")
        except ValueError as error:
            session.rollback()
            st.error(str(error))
    st.subheader("Ask CampusVoice")
    st.caption("Answers use approved circulars available to your section. If the circulars do not say, we will not guess.")
    if "ask_campusvoice_submission_key" not in st.session_state:
        st.session_state["ask_campusvoice_submission_key"] = str(uuid.uuid4())
    st.markdown("**Ask by voice**")
    voice_language = st.selectbox(
        "Spoken language", ["English", "Telugu"], key="campusvoice_voice_language"
    )
    st.caption("Allow microphone access when your browser asks. If it is unavailable or permission is denied, use the text question box below.")
    try:
        audio_recording = st.audio_input(
            "Record your question", sample_rate=16000, key="campusvoice_voice_recording"
        )
    except Exception as error:
        logging.getLogger(__name__).warning("Microphone widget unavailable: %s", type(error).__name__)
        audio_recording = None
        st.warning("Microphone access is unavailable. You can still ask by typing below.")
    if st.button("Transcribe and ask", key="campusvoice_voice_ask", type="primary"):
        if audio_recording is None or not audio_recording.getvalue():
            st.warning("No audio was recorded. Check microphone permission or type your question below.")
        else:
            try:
                transcript, result = ask_by_voice(
                    session,
                    user,
                    audio_recording.getvalue(),
                    voice_language,
                    st.session_state["ask_campusvoice_submission_key"],
                    audio_recording.type or "audio/wav",
                )
                session.commit()
                st.session_state["ask_campusvoice_submission_key"] = str(uuid.uuid4())
                st.markdown("**Transcription**")
                st.text(transcript)
                _show_question_answer(result)
                _read_answer_aloud(result)
            except AIExtractionError as error:
                st.error(str(error))
            except (ValueError, PermissionDeniedError) as error:
                session.rollback()
                st.error(str(error))

    st.markdown("**Type a question instead**")
    with st.form("ask_campusvoice_text_form"):
        text_question = st.text_input("Your question", max_chars=1000, key="ask_campusvoice_text")
        text_ask = st.form_submit_button("Ask by text")
    if text_ask:
        try:
            result = submit_question(
                session, user, text_question,
                st.session_state["ask_campusvoice_submission_key"],
            )
            session.commit()
            st.session_state["ask_campusvoice_submission_key"] = str(uuid.uuid4())
            _show_question_answer(result)
            _read_answer_aloud(result)
        except (AIExtractionError, ValueError, PermissionDeniedError) as error:
            session.rollback()
            st.error(str(error))

    st.markdown("**Previous questions and answers**")
    for item in list_student_questions(session, user):
        with st.expander(f"{item['question']} · {item['status']}"):
            _show_question_answer(item)


def _show_question_answer(item: dict) -> None:
    st.text(item.get("answer") or "No answer available yet.")
    for source in item.get("sources", []):
        page = f", page {source['page_number']}" if source.get("page_number") else ""
        st.caption(f"Source: {source['title']}{page}")
        st.text(source["excerpt"])


def _read_answer_aloud(item: dict) -> None:
    answer = item.get("answer")
    if not answer:
        return
    try:
        audio = synthesize_speech(answer)
        st.audio(audio, format="audio/wav")
    except AIExtractionError as error:
        st.info(f"The written answer is available; read-aloud audio could not be generated: {error}")
