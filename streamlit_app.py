"""CampusVoice web app. Start it with: streamlit run streamlit_app.py"""

import logging
import os

import streamlit as st
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from streamlit.errors import StreamlitSecretNotFoundError

from app import database
from app.auth import PermissionDeniedError
from app.database import SessionLocal
from app.models import College, UserRole
from scripts.init_db import initialize_database
from scripts.seed import COLLEGE_CODE, seed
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


class MissingDemoPasswordError(RuntimeError):
    """Raised when a new deployment needs demo accounts but has no password."""


def _demo_password() -> str | None:
    """Prefer Streamlit Cloud secrets, with environment fallback."""
    try:
        password = st.secrets.get("CAMPUSVOICE_PASSWORD")
    except (KeyError, StreamlitSecretNotFoundError):
        # Streamlit raises when no secrets file is configured; env vars remain
        # a supported local and deployment fallback.
        password = None
    return password or os.getenv("CAMPUSVOICE_PASSWORD")


def initialize_app_database() -> None:
    """Initialize schema, then add demo data only to an unseeded database."""
    initialize_database(database.engine)

    # Avoid requiring a password on every rerun once the demo college exists.
    with SessionLocal() as session:
        demo_exists = session.scalar(
            select(College.id).where(College.code == COLLEGE_CODE)
        ) is not None

    if demo_exists:
        return

    password = _demo_password()
    if not password:
        raise MissingDemoPasswordError(
            "CAMPUSVOICE_PASSWORD is required to create demo accounts. "
            "Set it in Streamlit Cloud App settings → Secrets, or as an "
            "environment variable."
        )
    seed(password)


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
    initialize_app_database()
    main()
except PermissionDeniedError as error:
    st.error(str(error))
except MissingDemoPasswordError as error:
    st.error(str(error))
except SQLAlchemyError:
    # Details go to the terminal, not to the person using the website.
    logging.getLogger(__name__).exception("Database error")
    st.error("The database is unavailable. Check the terminal for details.")
