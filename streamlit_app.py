"""CampusVoice web app. Start it with: streamlit run streamlit_app.py"""

import logging

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from app.auth import PermissionDeniedError
from app.database import SessionLocal
from app.models import UserRole
from ui.acknowledgements_page import show_acknowledgements_page
from ui.circular_page import show_circular_page
from ui.dashboards import (
    show_admin_dashboard,
    show_faculty_dashboard,
    show_student_dashboard,
)
from ui.login_page import show_login_page
from ui.whatsapp_page import show_whatsapp_page
from ui.reminders_page import show_reminders_page
from ui.questions_page import show_questions_page
from ui.session import end_session, get_logged_in_user

DASHBOARDS = {
    UserRole.ADMIN: show_admin_dashboard,
    UserRole.FACULTY: show_faculty_dashboard,
    UserRole.STUDENT: show_student_dashboard,
}


def main() -> None:
    with SessionLocal() as session:
        user = get_logged_in_user(session)
        if user is None:
            show_login_page(session)
            return

        with st.sidebar:
            st.header("📢 CampusVoice")
            st.text(user.college_name)
            st.text(user.full_name)
            st.text(f"Role: {user.role.value.title()}")
            st.button("Log out", on_click=end_session)
            page = "Dashboard"
            if user.role == UserRole.FACULTY:
                page = st.radio(
                    "Page",
                    ["Dashboard", "Upload circular", "Acknowledgements", "WhatsApp notifications", "Reminder history", "Student questions"],
                    key="faculty_page",
                )

        if page == "Upload circular":
            show_circular_page(session, user)
        elif page == "Acknowledgements":
            show_acknowledgements_page(session, user)
        elif page == "WhatsApp notifications":
            show_whatsapp_page(session, user)
        elif page == "Reminder history":
            show_reminders_page(session, user)
        elif page == "Student questions":
            show_questions_page(session, user)
        else:
            # The role from the database decides which dashboard is shown.
            DASHBOARDS[user.role](session, user)


st.set_page_config(page_title="CampusVoice", page_icon="📢")

try:
    main()
except PermissionDeniedError as error:
    st.error(str(error))
except SQLAlchemyError:
    # Details go to the terminal, not to the person using the website.
    logging.getLogger(__name__).exception("Database error")
    st.error("The database is unavailable. Check the terminal for details.")
