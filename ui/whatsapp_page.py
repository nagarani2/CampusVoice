"""Faculty controls for simulated circular notifications."""
import streamlit as st
from sqlalchemy.orm import Session
from app.auth import CurrentUser
from app.circular_services import list_my_circulars
from app.whatsapp_services import list_notifications, retry_notification, send_notifications

def show_whatsapp_page(session: Session, user: CurrentUser) -> None:
    st.title("WhatsApp notifications (simulation)")
    st.caption("No messages are sent through WhatsApp or Meta.")
    items = list_my_circulars(session, user)
    if not items:
        st.info("Approve a circular before sending notifications.")
        return
    choices = {item["id"]: item for item in items if item["sections"]}
    if not choices:
        st.info("Send an approved circular to sections first.")
        return
    circular_id = st.selectbox("Approved circular", list(choices), format_func=lambda i: f"#{i} {choices[i]['title']}")
    simulate_failure = st.checkbox("Simulate one delivery failure (to demonstrate retry)")
    if st.button("Send simulated notifications", type="primary"):
        count = send_notifications(session, user, circular_id, simulate_failure=simulate_failure)
        session.commit()
        if count:
            st.success(f"Created {count} new simulated notification(s) for consenting students.")
        else:
            tracked = list_notifications(session, user, circular_id)
            if tracked:
                st.info(
                    "No new notifications created. Existing notification records "
                    f"are already tracked for this circular ({len(tracked)} record(s))."
                )
            else:
                st.info("No new notifications created: no active, consenting students match the target sections.")
    rows = list_notifications(session, user, circular_id)
    if rows:
        st.dataframe([{k: v for k, v in row.items() if k != "id"} for row in rows], hide_index=True)
        failed = [row for row in rows if row["Status"] == "failed"]
        for row in failed:
            if st.button(f"Retry {row['Student']}", key=f"retry_{row['id']}"):
                retry_notification(session, user, row["id"])
                session.commit()
                st.rerun()
    else:
        st.info("No opted-in students have been notified yet.")
