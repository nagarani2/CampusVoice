"""The login screen."""

import streamlit as st
from sqlalchemy.orm import Session

from app.auth import authenticate
from ui.session import start_session


def show_login_page(session: Session) -> None:
    st.title("📢 CampusVoice")
    st.caption("College circulars, in one place.")

    # A form sends all three values together when the button is pressed.
    with st.form("login_form"):
        college_code = st.text_input(
            "College code", max_chars=20, placeholder="Example: GFDC"
        )
        email = st.text_input("Email", max_chars=254)
        password = st.text_input("Password", type="password", max_chars=72)
        submitted = st.form_submit_button("Log in", type="primary")

    if not submitted:
        return
    if not college_code.strip() or not email.strip() or not password:
        st.error("Enter your college code, email and password.")
        return

    user = authenticate(session, college_code, email, password)
    if user is None:
        st.error(
            "Login failed. Check your details or contact your administrator."
        )
        return

    start_session(user)
    st.rerun()  # Run the page again, now as a logged-in user.
