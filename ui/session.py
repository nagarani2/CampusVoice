"""Keeps track of who is logged in, using Streamlit session state."""

import streamlit as st
from sqlalchemy.orm import Session

from app.auth import CurrentUser, get_current_user

AUTH_KEY = "auth"


def start_session(user: CurrentUser) -> None:
    """Remember only two ID numbers. Never the password or its hash."""
    st.session_state.clear()
    st.session_state[AUTH_KEY] = {
        "user_id": user.user_id,
        "college_id": user.college_id,
    }


def end_session() -> None:
    """Forget everything about the current user."""
    st.session_state.clear()


def get_logged_in_user(session: Session) -> CurrentUser | None:
    """Check the database on every page run, so deactivation takes effect."""
    auth = st.session_state.get(AUTH_KEY)
    if auth is None:
        return None
    user = get_current_user(session, auth["user_id"], auth["college_id"])
    if user is None:
        end_session()
        st.warning("Your session has ended. Please contact your administrator.")
    return user
