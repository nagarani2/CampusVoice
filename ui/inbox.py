"""The circular inbox on the student dashboard."""

import streamlit as st
from sqlalchemy.orm import Session

from app.auth import CurrentUser, PermissionDeniedError
from app.inbox_services import acknowledge_circular, list_student_circulars
from app.schema_check import UPGRADE_MESSAGE, missing_milestone_4_parts
from ui.text import plain

MESSAGE_KEY = "inbox_message"


def show_student_inbox(session: Session, user: CurrentUser) -> None:
    st.subheader("Circular inbox")
    if missing_milestone_4_parts(session.connection()):
        st.error(UPGRADE_MESSAGE)
        return

    message = st.session_state.pop(MESSAGE_KEY, None)
    if message:
        st.success(message)

    circulars = list_student_circulars(session, user)
    if not circulars:
        st.info("There are no circulars for your section yet.")
        return

    waiting = sum(item["acknowledged_at"] is None for item in circulars)
    st.caption(f"Waiting for your acknowledgement: {waiting} of {len(circulars)}")
    for item in circulars:
        _show_circular(session, user, item)


def _show_circular(session: Session, user: CurrentUser, item: dict) -> None:
    done = item["acknowledged_at"]
    # The icon is part of the label: Streamlit 1.56's test tool does not see
    # an expander that uses the separate "icon" setting.
    label = f"{'✅' if done else '🔔'} {plain(item['title'])}"
    # Circulars that still need attention start open.
    with st.expander(label, expanded=done is None):
        st.caption(f"Uploaded: {item['uploaded_at']}")
        details = [
            ("Important dates and deadlines", item["important_dates"]),
            ("Required actions", item["student_actions"]),
            ("English summary", item["summary_en"]),
            ("Telugu summary", item["summary_te"]),
        ]
        for label, value in details:
            st.markdown(f"**{label}**")
            st.markdown(plain(value) if value else "Not provided")

        if done:
            st.success(f"Acknowledged on {done}")
        elif st.button("Acknowledge", key=f"acknowledge_{item['id']}", type="primary"):
            try:
                recorded = acknowledge_circular(session, user, item["id"])
                session.commit()
            except PermissionDeniedError as error:
                session.rollback()
                st.error(str(error))
                return
            st.session_state[MESSAGE_KEY] = (
                "Your acknowledgement was saved."
                if recorded
                else "You had already acknowledged this circular."
            )
            st.rerun()
