"""Fill the database with fictional demo data."""

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models import College, Section, UserRole
from app.schemas import StudentInput
from app.services import assign_faculty, create_student, create_user
from scripts.helpers import get_temporary_password, require_tables

COLLEGE_NAME = "Greenfield Demo College"
COLLEGE_CODE = "GFDC"
SECTION_NAMES = ["CSE-A", "CSE-B", "AIDS-A", "ECE-A"]

# (name, email, sections taught)
FACULTY = [
    ("Meera Sample", "meera.faculty@example.edu", ["CSE-A", "CSE-B"]),
    ("Ravi Sample", "ravi.faculty@example.edu", ["AIDS-A", "ECE-A"]),
]

STUDENT_FIRST_NAMES = [
    "Aarav", "Diya", "Kabir", "Ananya", "Vihaan",
    "Isha", "Arjun", "Sara", "Rohan", "Nisha",
    "Aditya", "Kavya", "Farhan", "Pooja", "Joel",
    "Sneha", "Harpreet", "Lakshmi", "Imran", "Tara",
]


def seed(password: str) -> bool:
    """Add all demo data. Return False if it is already there."""
    # session.begin() commits on success and rolls back on any error.
    with SessionLocal() as session, session.begin():
        if session.scalar(select(College).where(College.code == COLLEGE_CODE)):
            return False

        college = College(name=COLLEGE_NAME, code=COLLEGE_CODE)
        session.add(college)
        session.flush()

        sections = {}
        for name in SECTION_NAMES:
            section = Section(college_id=college.id, name=name)
            session.add(section)
            session.flush()
            sections[name] = section

        create_user(
            session, college.id, "Demo Admin", "admin@example.edu",
            password, UserRole.ADMIN,
        )

        for full_name, email, taught in FACULTY:
            faculty = create_user(
                session, college.id, full_name, email, password, UserRole.FACULTY
            )
            for section_name in taught:
                assign_faculty(
                    session, college.id, faculty.id, sections[section_name].id
                )

        for index, first_name in enumerate(STUDENT_FIRST_NAMES):
            number = index + 1
            data = StudentInput(
                full_name=f"{first_name} Demo",
                email=f"student{number:02d}@example.edu",
                roll_number=f"GF26{number:03d}",
                # 0,1,2,3,0,1,... spreads 5 students into each section.
                section_name=SECTION_NAMES[index % len(SECTION_NAMES)],
            )
            create_student(session, college.id, data, password)

    return True


def main() -> None:
    require_tables()
    with SessionLocal() as session:
        if session.scalar(select(College).where(College.code == COLLEGE_CODE)):
            print("Demo data already exists. Nothing was changed.")
            return

    password = get_temporary_password()
    print("Creating demo data. This takes a few seconds...")
    try:
        created = seed(password)
    except (ValueError, SQLAlchemyError) as error:
        raise SystemExit(f"Seeding failed. Nothing was saved. Reason: {error}")

    if not created:
        print("Demo data already exists. Nothing was changed.")
        return
    print("Created 1 college, 4 sections, 1 admin, 2 faculty and 20 students.")
    print("Admin email: admin@example.edu")


if __name__ == "__main__":
    main()
