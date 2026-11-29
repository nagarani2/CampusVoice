"""Faculty review of unanswered student circular questions."""
import streamlit as st
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.question_services import list_faculty_questions, update_question_status


def show_questions_page(session: Session, user: CurrentUser) -> None:
    st.title("Unanswered student questions")
    rows = list_faculty_questions(session, user)
    if not rows:
        st.info("There are no student questions for your assigned sections.")
        return
    for item in rows:
        with st.expander(f"{item['status'].title()}: {item['question'][:100]}"):
            st.caption(f"Student: {item['student_name']} | Submitted: {item['submitted_at']}")
            st.text(item["question"])
            if item["answer"]:
                st.markdown("**CampusVoice answer**")
                st.text(item["answer"])
            if item["sources"]:
                st.markdown("**Retrieved circular evidence**")
                for source in item["sources"]:
                    page = f", page {source['page_number']}" if source.get("page_number") else ""
                    st.caption(f"{source['title']}{page}")
                    st.text(source["excerpt"])
            left, right = st.columns(2)
            if item["status"] == "unanswered" and left.button("Mark reviewed", key=f"review_{item['id']}"):
                update_question_status(session, user, item["id"], "reviewed")
                session.commit()
                st.rerun()
            if item["status"] != "resolved" and right.button("Mark resolved", key=f"resolve_{item['id']}"):
                update_question_status(session, user, item["id"], "resolved")
                session.commit()
                st.rerun()
