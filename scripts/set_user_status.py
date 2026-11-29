"""Activate or deactivate one user. Nothing is deleted."""

import argparse

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models import College, User
from scripts.helpers import require_tables


def main() -> None:
    parser = argparse.ArgumentParser(description="Change a user's status.")
    parser.add_argument("--college-code", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--status", required=True, choices=["active", "inactive"])
    args = parser.parse_args()

    require_tables()
    try:
        with SessionLocal() as session, session.begin():
            user = session.scalar(
                select(User)
                .join(College, College.id == User.college_id)
                .where(
                    College.code == args.college_code.strip().upper(),
                    User.email == args.email.strip().lower(),
                )
            )
            if user is None:
                raise SystemExit("User not found. Nothing was changed.")
            user.is_active = args.status == "active"
    except SQLAlchemyError as error:
        raise SystemExit(f"Database error. Nothing was changed.\n{error}")
    print(f"{args.email} is now {args.status}.")


if __name__ == "__main__":
    main()
