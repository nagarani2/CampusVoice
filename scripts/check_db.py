"""Show what is in the database and optionally test one login."""

import argparse
from getpass import getpass

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    Circular,
    CircularAcknowledgement,
    CircularSection,
    College,
    FacultySection,
    Section,
    Student,
    User,
)
from app.security import verify_password
from scripts.helpers import require_tables


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the database.")
    parser.add_argument("--college-code", default="GFDC")
    parser.add_argument("--email", help="Also test the password of this user")
    args = parser.parse_args()

    require_tables()
    with SessionLocal() as session:
        college = session.scalar(
            select(College).where(College.code == args.college_code.upper())
        )
        if college is None:
            raise SystemExit("College not found. Run: python -m scripts.seed")

        print(f"College: {college.name} ({college.code})")
        for label, model in [
            ("Sections", Section),
            ("Users", User),
            ("Students", Student),
            ("Faculty-section links", FacultySection),
            ("Circulars", Circular),
            ("Circular-section targets", CircularSection),
            ("Acknowledgements", CircularAcknowledgement),
        ]:
            count = session.scalar(
                select(func.count())
                .select_from(model)
                .where(model.college_id == college.id)
            )
            print(f"{label}: {count}")

        role_counts = session.execute(
            select(User.role, func.count())
            .where(User.college_id == college.id)
            .group_by(User.role)
        )
        for role, count in role_counts:
            print(f"  Role {role.value}: {count}")

        if args.email:
            user = session.scalar(
                select(User).where(
                    User.college_id == college.id,
                    User.email == args.email.strip().lower(),
                )
            )
            password = getpass("Password: ")
            if user and user.is_active and verify_password(password, user.password_hash):
                print(f"Login OK. Role: {user.role.value}")
            else:
                print("Login failed: wrong email or password.")


if __name__ == "__main__":
    main()
