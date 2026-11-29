"""The faculty page showing who has acknowledged each circular."""

import streamlit as st
from sqlalchemy.orm import Session

from app.auth import CurrentUser, require_role
from app.circular_services import list_my_circulars, send_circular_to_sections
from app.dashboard_services import get_faculty_sections
from app.inbox_services import get_acknowledgement_status
from app.models import UserRole
from app.schema_check import UPGRADE_MESSAGE, missing_milestone_4_parts

MESSAGE_KEY = "acknowledgement_message"


def show_acknowledgements_page(session: Session, user: CurrentUser) -> None:
    require_role(session, user, UserRole.FACULTY)
    st.title("Acknowledgements")
    if missing_milestone_4_parts(session.connection()):
        st.error(UPGRADE_MESSAGE)
        return

    message = st.session_state.pop(MESSAGE_KEY, None)
    if message:
        st.success(message)

    circulars = {item["id"]: item for item in list_my_circulars(session, user)}
    if not circulars:
        st.info("You have not approved any circulars yet.")
        return

    unsent = sum(not item["sections"] for item in circulars.values())
    if unsent:
        st.warning(f"Approved circulars not sent to any section yet: {unsent}")

    circular_id = st.selectbox(
        "Your circular",
        list(circulars),
        format_func=lambda number: f"#{number}  {circulars[number]['title']}",
        key="acknowledgement_circular",
    )
    circular = circulars[circular_id]
    if circular["sections"]:
        _show_status(session, user, circular_id, circular["sections"])
    else:
        _show_send_step(session, user, circular_id)


def _show_send_step(session: Session, user: CurrentUser, circular_id: int) -> None:
    st.info("Students cannot see this circular until you send it to a section.")
    names = {
        section["id"]: section["name"]
        for section in get_faculty_sections(session, user)
    }
    chosen = st.multiselect(
        "Sections",
        list(names),
        format_func=names.get,
        key=f"send_sections_{circular_id}",
    )
    confirmed = st.checkbox(
        "These sections are correct. I know this cannot be changed later.",
        key=f"send_confirmed_{circular_id}",
    )
    if not st.button("Send to students", type="primary"):
        return
    if not confirmed:
        st.error("Tick the confirmation box before sending.")
        return
    try:
        send_circular_to_sections(session, user, circular_id, chosen)
        session.commit()
    except ValueError as error:
        session.rollback()
        st.error(str(error))
        return
    st.session_state[MESSAGE_KEY] = "The circular was sent to the chosen sections."
    st.rerun()


def _show_status(
    session: Session, user: CurrentUser, circular_id: int, sent_to: list[str]
) -> None:
    status = get_acknowledgement_status(session, user, circular_id)
    st.text(f"Sent to: {', '.join(sent_to)}")
    hidden = sorted(set(sent_to) - set(status["sections"]))
    if hidden:
        st.warning(
            f"Students of {', '.join(hidden)} are hidden: that section is no "
            "longer assigned to you."
        )

    first, second = st.columns(2)
    first.metric("Acknowledged", len(status["acknowledged"]))
    second.metric("Pending", len(status["pending"]))
    # Pressing any button reloads the page, which reads the latest data.
    st.button("Refresh")

    for heading, rows, empty in [
        ("Pending students", status["pending"], "No students are pending."),
        (
            "Acknowledged students",
            status["acknowledged"],
            "No student has acknowledged this circular yet.",
        ),
    ]:
        st.subheader(heading)
        if rows:
            st.dataframe(rows, hide_index=True)
        else:
            st.info(empty)
