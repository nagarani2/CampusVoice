"""Tests the student inbox and acknowledgement screens without a browser."""

import unittest

from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from app.database import BASE_DIR, SessionLocal, engine
from app.models import Circular, CircularAcknowledgement, CircularSection
from tests.m3_helpers import TELUGU_SUMMARY, make_pdf
from tests.m4_helpers import InboxTestCase


class AppCase(InboxTestCase):
    def setUp(self):
        super().setUp()
        SessionLocal.configure(bind=self.engine)
        self.addCleanup(SessionLocal.configure, bind=engine)

    def open_app(self, user, page=None):
        path = str(BASE_DIR / "streamlit_app.py")
        self.app = AppTest.from_file(path, default_timeout=30)
        self.app.session_state["auth"] = {
            "user_id": user.id,
            "college_id": user.college_id,
        }
        self.app.run()
        if page:
            self.app.sidebar.radio[0].set_value(page).run()
        self.assert_no_crash()

    def assert_no_crash(self):
        self.assertEqual(len(self.app.exception), 0)

    def buttons(self, label):
        return [button for button in self.app.button if button.label == label]

    def click(self, label, number=0):
        self.buttons(label)[number].click().run()
        self.assert_no_crash()

    def page_text(self):
        elements = [
            *self.app.markdown,
            *self.app.caption,
            *self.app.info,
            *self.app.success,
            *self.app.warning,
            *self.app.error,
            *self.app.text,
        ]
        return "\n".join(element.value for element in elements)

    def titles(self):
        """Circular titles in the inbox, without the status icon."""
        return [expander.label.split(" ", 1)[1] for expander in self.app.expander]

    def icons(self):
        return [expander.label.split(" ", 1)[0] for expander in self.app.expander]


class StudentInboxTests(AppCase):
    def test_shows_every_required_detail(self):
        self.publish()
        self.open_app(self.student)
        self.assertEqual(self.titles(), ["Exam Fee Notice"])
        text = self.page_text()
        for expected in (
            "Uploaded:",
            "Important dates and deadlines",
            "Required actions",
            "Pay the exam fee",
            "English summary",
            "Students must pay the exam fee on time",
            "Telugu summary",
            TELUGU_SUMMARY.split()[0],
            "Waiting for your acknowledgement: 1 of 1",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertEqual(len(self.buttons("Acknowledge")), 1)

    def test_acknowledge_saves_and_removes_the_button(self):
        circular_id = self.publish()
        self.open_app(self.student)
        self.assertEqual(self.icons(), ["🔔"])
        self.click("Acknowledge")
        self.assertEqual(self.icons(), ["✅"])

        rows = self.session.scalars(select(CircularAcknowledgement)).all()
        self.assertEqual(
            [(row.circular_id, row.student_user_id) for row in rows],
            [(circular_id, self.student.id)],
        )
        self.assertEqual(self.buttons("Acknowledge"), [])
        self.assertIn("Your acknowledgement was saved", self.page_text())
        self.assertIn("Acknowledged on", self.page_text())
        self.assertIn("0 of 1", self.page_text())

        self.open_app(self.student)  # A new login still shows it as done.
        self.assertEqual(self.buttons("Acknowledge"), [])
        self.assertEqual(self.acknowledgement_count(), 1)

    def test_stale_screen_does_not_create_a_duplicate(self):
        circular_id = self.publish()
        self.open_app(self.student)  # Button is on screen.
        self.acknowledge(circular_id)  # Acknowledged in another tab.
        self.click_if_present("Acknowledge")
        self.assertEqual(self.acknowledgement_count(), 1)
        self.assertEqual(self.buttons("Acknowledge"), [])

    def click_if_present(self, label):
        if self.buttons(label):
            self.click(label)

    def test_each_button_acknowledges_its_own_circular(self):
        first = self.publish(title="First")
        self.publish(title="Second")
        self.open_app(self.student)
        self.assertEqual(self.titles(), ["Second", "First"])
        self.click("Acknowledge", number=1)
        saved = self.session.scalars(select(CircularAcknowledgement)).one()
        self.assertEqual(saved.circular_id, first)
        self.assertEqual(len(self.buttons("Acknowledge")), 1)

    def test_other_section_and_college_see_nothing(self):
        self.publish()
        for user in (self.student_2, self.student_3, self.other_student):
            with self.subTest(email=user.email):
                self.open_app(user)
                self.assertEqual(self.titles(), [])
                self.assertEqual(self.buttons("Acknowledge"), [])
                self.assertIn("no circulars for your section", self.page_text())
                self.assertNotIn("exam fee", self.page_text().lower())

    def test_saved_text_is_not_treated_as_markdown(self):
        circular_id = self.publish(title="**Bold** [link](http://example.com)")
        self.assertTrue(circular_id)
        self.open_app(self.student)
        self.assertIn(r"\*\*Bold\*\* \[link\]", self.titles()[0])

    def test_student_cannot_open_faculty_pages(self):
        self.publish()
        self.open_app(self.student)
        self.app.session_state["faculty_page"] = "Acknowledgements"
        self.app.run()
        self.assertEqual(self.app.title[0].value, "Student dashboard")
        self.assertEqual(len(self.app.sidebar.radio), 0)
        self.assertEqual(len(self.app.dataframe), 0)

    def test_admin_dashboard_has_no_inbox_or_acknowledgements(self):
        self.publish()
        self.open_app(self.admin)
        self.assertEqual(self.app.title[0].value, "Admin dashboard")
        self.assertEqual(len(self.app.sidebar.radio), 0)
        self.assertEqual(self.buttons("Acknowledge"), [])
        self.assertEqual(len(self.app.metric), 3)


class FacultyAcknowledgementPageTests(AppCase):
    def metrics(self):
        return {metric.label: metric.value for metric in self.app.metric}

    def table_rolls(self):
        return [list(table.value["Roll number"]) for table in self.app.dataframe]

    def test_shows_pending_then_acknowledged(self):
        circular_id = self.publish()
        self.open_app(self.faculty, "Acknowledgements")
        self.assertEqual(self.metrics(), {"Acknowledged": "0", "Pending": "2"})
        self.assertEqual(self.table_rolls(), [["A001", "A004"]])

        self.acknowledge(circular_id, self.mate)
        self.click("Refresh")
        self.assertEqual(self.metrics(), {"Acknowledged": "1", "Pending": "1"})
        self.assertEqual(self.table_rolls(), [["A001"], ["A004"]])
        self.assertIn("Sent to: SEC-1", self.page_text())

    def test_lists_only_own_circulars(self):
        self.publish(title="Mine")
        self.publish(self.faculty_2, "Colleague", sections=[self.section_2])
        self.publish(self.other_faculty, "Other college", sections=[self.other_section])
        self.open_app(self.faculty, "Acknowledgements")
        options = self.app.selectbox[0].options
        self.assertEqual(len(options), 1)
        self.assertIn("Mine", options[0])

    def test_switching_circulars(self):
        first = self.publish(title="First")
        self.publish(title="Second", sections=[self.section_3])
        self.open_app(self.faculty, "Acknowledgements")
        self.assertEqual(self.table_rolls(), [["A005"]])
        self.app.selectbox[0].set_value(first).run()
        self.assertEqual(self.table_rolls(), [["A001", "A004"]])

    def test_no_circulars_yet(self):
        self.open_app(self.faculty, "Acknowledgements")
        self.assertIn("not approved any circulars", self.page_text())

    def test_send_an_old_circular(self):
        circular_id = self.publish()
        # Remove the target, so it looks like a Milestone 3 circular.
        self.session.delete(self.session.scalars(select(CircularSection)).one())
        self.session.commit()

        self.open_app(self.faculty, "Acknowledgements")
        self.assertIn("not sent to any section yet: 1", self.page_text())
        # Only the faculty member's own sections are offered.
        self.assertEqual(self.app.multiselect[0].options, ["SEC-1", "SEC-3"])

        self.click("Send to students")
        self.assertIn("confirmation", self.app.error[0].value)
        self.app.checkbox[0].check().run()
        self.click("Send to students")
        self.assertIn("at least one section", self.app.error[0].value)
        self.assertEqual(self.session.scalars(select(CircularSection)).all(), [])

        self.app.multiselect[0].set_value([self.section_3.id]).run()
        self.click("Send to students")
        self.assertIn("was sent", self.page_text())
        target = self.session.scalars(select(CircularSection)).one()
        self.assertEqual(
            (target.circular_id, target.section_id), (circular_id, self.section_3.id)
        )
        self.assertEqual(self.buttons("Send to students"), [])
        self.assertEqual(self.metrics(), {"Acknowledged": "0", "Pending": "1"})


class ApprovalSectionScreenTests(AppCase):
    def start_manual_draft(self):
        self.open_app(self.faculty, "Upload circular")
        self.click("Enter details manually")
        boxes = [*self.app.text_input, *self.app.text_area]
        values = {
            "Circular title": "Holiday notice",
            "Target audience": "Students",
            "English summary": "The college is closed on Friday.",
        }
        for box in boxes:
            if box.label in values:
                box.input(values[box.label])
        self.app.checkbox[0].check().run()

    def test_offers_only_own_sections(self):
        self.start_manual_draft()
        self.assertEqual(self.app.multiselect[0].options, ["SEC-1", "SEC-3"])
        self.assertEqual(self.app.multiselect[0].value, [])

    def test_approval_without_a_section_is_refused(self):
        self.start_manual_draft()
        self.click("Approve and save")
        self.assertIn("at least one section", self.app.error[0].value)
        self.assertEqual(self.session.scalars(select(Circular)).all(), [])
        self.assertEqual(self.app.text_input[0].value, "Holiday notice")

    def test_chosen_sections_survive_page_changes_and_are_saved(self):
        self.start_manual_draft()
        both = [self.section_1.id, self.section_3.id]
        self.app.multiselect[0].set_value(both).run()
        self.app.sidebar.radio[0].set_value("Acknowledgements").run()
        self.app.sidebar.radio[0].set_value("Upload circular").run()
        self.assertEqual(self.app.multiselect[0].value, both)
        self.app.checkbox[0].check().run()
        self.click("Approve and save")
        saved = self.session.scalars(select(CircularSection.section_id)).all()
        self.assertEqual(sorted(saved), sorted(both))

    def test_pdf_flow_reaches_the_student(self):
        self.open_app(self.faculty, "Upload circular")
        self.app.file_uploader[0].upload(
            "notice.pdf", make_pdf(), "application/pdf"
        ).run()
        self.click("Enter details manually")
        self.app.text_input[0].input("Lab timings")
        self.app.text_input[1].input("SEC-1 students")
        boxes = {box.label: box for box in self.app.text_area}
        boxes["English summary"].input("The lab opens at 9 in the morning.")
        self.app.multiselect[0].set_value([self.section_1.id]).run()
        self.app.checkbox[0].check().run()
        self.click("Approve and save")

        self.open_app(self.student)
        self.assertEqual(self.titles(), ["Lab timings"])


class NotUpgradedTests(AppCase):
    def setUp(self):
        super().setUp()
        CircularAcknowledgement.__table__.drop(self.engine)
        CircularSection.__table__.drop(self.engine)

    def test_pages_ask_for_the_upgrade(self):
        for user, page in [
            (self.student, None),
            (self.faculty, "Upload circular"),
            (self.faculty, "Acknowledgements"),
        ]:
            with self.subTest(email=user.email, page=page):
                self.open_app(user, page)
                self.assertIn("scripts.migrate_m4", self.app.error[0].value)

    def test_other_dashboards_still_work(self):
        for user, title in [
            (self.admin, "Admin dashboard"),
            (self.faculty, "Faculty dashboard"),
        ]:
            self.open_app(user)
            self.assertEqual(self.app.title[0].value, title)
            self.assertEqual(len(self.app.error), 0)


if __name__ == "__main__":
    unittest.main()
