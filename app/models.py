"""Database tables for CampusVoice.

Every table except "colleges" has a college_id column. The two-column foreign
keys make the database reject links between records of different colleges.
"""

import enum
from datetime import datetime

from sqlalchemy import (
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class UserRole(enum.StrEnum):
    ADMIN = "admin"
    FACULTY = "faculty"
    STUDENT = "student"


class College(Base):
    __tablename__ = "colleges"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    code: Mapped[str] = mapped_column(String(20), unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Section(Base):
    __tablename__ = "sections"
    __table_args__ = (
        UniqueConstraint("college_id", "name"),
        # Needed so other tables can reference (college_id, id) together.
        UniqueConstraint("college_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    name: Mapped[str] = mapped_column(String(30))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # The same email may exist in two colleges, but only once in each.
        UniqueConstraint("college_id", "email"),
        UniqueConstraint("college_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(60))
    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            # Store "admin" (the value), not "ADMIN" (the Python name).
            values_callable=lambda roles: [role.value for role in roles],
            native_enum=False,
            create_constraint=True,
            name="user_role",
        )
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Student(Base):
    """Extra details for a user whose role is "student"."""

    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("college_id", "roll_number"),
        UniqueConstraint("user_id"),
        ForeignKeyConstraint(
            ["college_id", "user_id"], ["users.college_id", "users.id"]
        ),
        ForeignKeyConstraint(
            ["college_id", "section_id"], ["sections.college_id", "sections.id"]
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    user_id: Mapped[int]
    section_id: Mapped[int]
    roll_number: Mapped[str] = mapped_column(String(20))


class FacultySection(Base):
    """Which faculty member teaches which section (many-to-many)."""

    __tablename__ = "faculty_sections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["college_id", "faculty_user_id"], ["users.college_id", "users.id"]
        ),
        ForeignKeyConstraint(
            ["college_id", "section_id"], ["sections.college_id", "sections.id"]
        ),
    )

    # Together, these two primary keys prevent duplicate assignments.
    faculty_user_id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)


class CircularStatus(enum.StrEnum):
    APPROVED = "approved"


class ExtractionMethod(enum.StrEnum):
    AI = "ai"
    MANUAL = "manual"


class Circular(Base):
    """A circular that a faculty member reviewed and approved."""

    __tablename__ = "circulars"
    __table_args__ = (
        # The same PDF file can be approved only once in each college.
        UniqueConstraint("college_id", "file_sha256"),
        # Needed so other tables can reference (college_id, id) together.
        # An index (not a constraint) can be added to an existing table.
        Index("uq_circulars_college_id_id", "college_id", "id", unique=True),
        ForeignKeyConstraint(
            ["college_id", "faculty_user_id"], ["users.college_id", "users.id"]
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    faculty_user_id: Mapped[int] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(String(200))
    target_audience: Mapped[str] = mapped_column(String(500))
    important_dates: Mapped[str] = mapped_column(Text)  # One date per line.
    student_actions: Mapped[str] = mapped_column(Text)  # One action per line.
    summary_en: Mapped[str] = mapped_column(Text)
    summary_te: Mapped[str] = mapped_column(Text)
    # Empty when the details were typed without a file.
    original_filename: Mapped[str | None] = mapped_column(String(255))
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    extraction_method: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20))
    # Both times are stored in UTC.
    uploaded_at: Mapped[datetime]
    approved_at: Mapped[datetime]


class CircularSection(Base):
    """Which sections a circular was sent to (many-to-many)."""

    __tablename__ = "circular_sections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["college_id", "circular_id"], ["circulars.college_id", "circulars.id"]
        ),
        ForeignKeyConstraint(
            ["college_id", "section_id"], ["sections.college_id", "sections.id"]
        ),
    )

    # Together, these two primary keys prevent duplicate targets.
    circular_id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)


class CircularAcknowledgement(Base):
    """One student's confirmation that they have seen one circular."""

    __tablename__ = "circular_acknowledgements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["college_id", "circular_id"], ["circulars.college_id", "circulars.id"]
        ),
        ForeignKeyConstraint(
            ["college_id", "student_user_id"], ["users.college_id", "users.id"]
        ),
        # Only a section the circular was sent to can be recorded.
        ForeignKeyConstraint(
            ["circular_id", "section_id"],
            ["circular_sections.circular_id", "circular_sections.section_id"],
        ),
    )

    # One row per circular and student, so nobody can acknowledge twice.
    circular_id: Mapped[int] = mapped_column(primary_key=True)
    student_user_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    # The student's section at the time of acknowledging.
    section_id: Mapped[int]
    # Stored in UTC.
    acknowledged_at: Mapped[datetime]


class WhatsAppRegistration(Base):
    """Student supplied number and explicit opt-in for simulated WhatsApp."""

    __tablename__ = "whatsapp_registrations"
    __table_args__ = (
        ForeignKeyConstraint(["college_id", "student_user_id"], ["users.college_id", "users.id"]),
    )

    student_user_id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    phone_number: Mapped[str] = mapped_column(String(20))
    consent: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class WhatsAppNotification(Base):
    """One simulated notification per circular and opted-in student."""

    __tablename__ = "whatsapp_notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    circular_id: Mapped[int] = mapped_column(index=True)
    student_user_id: Mapped[int] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(20), default="sent")
    attempts: Mapped[int] = mapped_column(default=1)
    last_attempt_at: Mapped[datetime]
    __table_args__ = (
        UniqueConstraint("circular_id", "student_user_id"),
        ForeignKeyConstraint(["college_id", "circular_id"], ["circulars.college_id", "circulars.id"]),
        ForeignKeyConstraint(["college_id", "student_user_id"], ["users.college_id", "users.id"]),
    )


class CircularReminder(Base):
    """In-app reminder with tracked simulated WhatsApp delivery."""

    __tablename__ = "circular_reminders"
    __table_args__ = (
        UniqueConstraint("circular_id", "student_user_id", "deadline_date", "days_before"),
        ForeignKeyConstraint(["college_id", "circular_id"], ["circulars.college_id", "circulars.id"]),
        ForeignKeyConstraint(["college_id", "student_user_id"], ["users.college_id", "users.id"]),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    circular_id: Mapped[int] = mapped_column(index=True)
    student_user_id: Mapped[int] = mapped_column(index=True)
    deadline_date: Mapped[str] = mapped_column(String(10))
    days_before: Mapped[int]
    in_app_status: Mapped[str] = mapped_column(String(20), default="sent")
    in_app_attempts: Mapped[int] = mapped_column(default=1)
    in_app_last_attempt_at: Mapped[datetime]
    whatsapp_status: Mapped[str] = mapped_column(String(20), default="skipped")
    whatsapp_attempts: Mapped[int] = mapped_column(default=0)
    whatsapp_last_attempt_at: Mapped[datetime | None]


class CircularSourcePage(Base):
    """Extracted text retained from an approved uploaded circular page."""

    __tablename__ = "circular_source_pages"
    __table_args__ = (
        UniqueConstraint("college_id", "circular_id", "page_number"),
        ForeignKeyConstraint(["college_id", "circular_id"], ["circulars.college_id", "circulars.id"]),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    circular_id: Mapped[int] = mapped_column(index=True)
    page_number: Mapped[int]
    text: Mapped[str] = mapped_column(Text)


class StudentQuestion(Base):
    """Student Q&A history and questions needing faculty attention."""

    __tablename__ = "student_questions"
    __table_args__ = (
        UniqueConstraint("college_id", "student_user_id", "submission_key"),
        ForeignKeyConstraint(["college_id", "student_user_id"], ["users.college_id", "users.id"]),
        ForeignKeyConstraint(["college_id", "section_id"], ["sections.college_id", "sections.id"]),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"), index=True)
    student_user_id: Mapped[int] = mapped_column(index=True)
    section_id: Mapped[int] = mapped_column(index=True)
    submission_key: Mapped[str] = mapped_column(String(36))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), index=True)
    submitted_at: Mapped[datetime]
    reviewed_at: Mapped[datetime | None]
