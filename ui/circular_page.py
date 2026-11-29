"""The faculty page for uploading, reviewing and approving circulars."""

import streamlit as st
from sqlalchemy.orm import Session

from app.auth import CurrentUser, require_role
from app.circular_schemas import LIMITS
from app.circular_services import (
    CircularDraft,
    approve_circular,
    create_draft,
    list_my_circulars,
)
from app.dashboard_services import get_faculty_sections
from app.models import ExtractionMethod, UserRole
from app.schema_check import UPGRADE_MESSAGE, missing_milestone_4_parts
from ui.text import plain

DRAFT_KEY = "circular_draft"
MESSAGE_KEY = "circular_message"
UPLOAD_KEY = "circular_upload_number"

# (field name, label, is it a large box?)
FIELDS = [
    ("title", "Circular title", False),
    ("target_audience", "Target audience", False),
    ("important_dates", "Important dates and deadlines (one per line)", True),
    ("student_actions", "Required student actions (one per line)", True),
    ("summary_en", "English summary", True),
    ("summary_te", "Telugu summary (optional)", True),
]


def show_circular_page(session: Session, user: CurrentUser) -> None:
    require_role(session, user, UserRole.FACULTY)
    st.title("Upload circular")

    if missing_milestone_4_parts(session.connection()):
        st.error(UPGRADE_MESSAGE)
        return

    message = st.session_state.pop(MESSAGE_KEY, None)
    if message:
        st.success(message)

    draft = st.session_state.get(DRAFT_KEY)
    if draft is None:
        _show_upload_step(session, user)
    else:
        _show_review_step(session, user, draft)

    _show_saved_circulars(session, user)


def _show_upload_step(session: Session, user: CurrentUser) -> None:
    st.caption(
        "Extract with AI sends the PDF's text to Google Gemini. "
        "Do not use it for personal or confidential information."
    )
    # Changing the key gives an empty upload box after saving or discarding.
    number = st.session_state.get(UPLOAD_KEY, 0)
    uploaded = st.file_uploader(
        "Circular PDF (maximum 10 MB)", type=["pdf"], key=f"circular_pdf_{number}"
    )
    left, right = st.columns(2)
    use_ai = left.button("Extract with AI", type="primary")
    manual = right.button("Enter details manually")
    if not (use_ai or manual):
        return

    waiting = "Reading the circular..."
    if use_ai:
        waiting += " If Gemini is busy, this can take several minutes."
    try:
        with st.spinner(waiting):
            draft = create_draft(
                session,
                user,
                filename=uploaded.name if uploaded else None,
                data=uploaded.getvalue() if uploaded else None,
                use_ai=use_ai,
            )
    except ValueError as error:
        st.error(str(error))
        return

    st.session_state[DRAFT_KEY] = draft
    st.rerun()


def _show_review_step(
    session: Session, user: CurrentUser, draft: CircularDraft
) -> None:
    st.subheader("Review and approve")
    for notice in draft.notices:
        st.warning(notice)
    if draft.method == ExtractionMethod.AI:
        st.info(
            "AI filled in these fields and can make mistakes, including in "
            "Telugu. Compare them with the original circular."
        )
    if draft.filename:
        st.text(f"File: {draft.filename}")
    if draft.source_text:
        with st.expander("Text read from the PDF"):
            st.text_area(
                "PDF text",
                draft.source_text,
                height=250,
                disabled=True,
                key=f"{draft.draft_id}_source",
            )

    for name, label, is_large in FIELDS:
        key = f"{draft.draft_id}_{name}"
        # Refill the box if the user visited another page and came back.
        if key not in st.session_state:
            st.session_state[key] = draft.fields[name]
        widget = st.text_area if is_large else st.text_input
        draft.fields[name] = widget(label, key=key, max_chars=LIMITS[name])

    _choose_sections(session, user, draft)
    confirmed = st.checkbox(
        "I have checked these details and approve this circular",
        key=f"{draft.draft_id}_confirmed",
    )
    left, right = st.columns(2)
    approve = left.button("Approve and save", type="primary")
    if right.button("Discard draft"):
        _close_draft("Draft discarded. Nothing was saved.")

    if not approve:
        return
    if not confirmed:
        st.error("Tick the confirmation box before approving.")
        return
    try:
        circular_id = approve_circular(session, user, draft)
        session.commit()
    except ValueError as error:
        session.rollback()
        st.error(str(error))
        return
    _close_draft(
        f"Success! The circular was approved and saved (ID {circular_id}). "
        "Students of the chosen sections can now see it."
    )


def _choose_sections(session: Session, user: CurrentUser, draft: CircularDraft) -> None:
    names = {
        section["id"]: section["name"]
        for section in get_faculty_sections(session, user)
    }
    if not names:
        st.warning(
            "No sections are assigned to you, so this circular cannot be approved."
        )
    key = f"{draft.draft_id}_sections"
    # Refill the box if the user visited another page and came back.
    if key not in st.session_state:
        st.session_state[key] = [item for item in draft.section_ids if item in names]
    draft.section_ids = st.multiselect(
        "Send to sections (students of these sections will see it)",
        list(names),
        format_func=names.get,
        key=key,
    )


def _close_draft(message: str) -> None:
    """Remove the draft, then reload the page with a message."""
    st.session_state.pop(DRAFT_KEY, None)
    st.session_state[UPLOAD_KEY] = st.session_state.get(UPLOAD_KEY, 0) + 1
    st.session_state[MESSAGE_KEY] = message
    st.rerun()


def _show_saved_circulars(session: Session, user: CurrentUser) -> None:
    st.divider()
    st.subheader("My approved circulars")
    circulars = list_my_circulars(session, user)
    if not circulars:
        st.caption("None yet.")
        return

    for item in circulars:
        with st.expander(f"#{item['id']}  {plain(item['title'])}"):
            st.caption(
                f"Status: {item['status']} | Entry: {item['method']} | "
                f"Uploaded: {item['uploaded_at']} | Approved: {item['approved_at']}"
            )
            details = [
                ("Sent to", ", ".join(item["sections"]) or "Not sent to any section"),
                ("File", item["filename"]),
                ("Target audience", item["target_audience"]),
                ("Important dates", item["important_dates"]),
                ("Student actions", item["student_actions"]),
                ("English summary", item["summary_en"]),
                ("Telugu summary", item["summary_te"]),
            ]
            for label, value in details:
                st.markdown(f"**{label}**")
                st.markdown(plain(value) if value else "Not provided")
