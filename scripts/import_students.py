"""Import students from a CSV file into one college.

The import is all-or-nothing: if any row is wrong, no student is saved.
"""

import argparse
import csv
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models import College
from app.schemas import StudentInput
from app.services import create_student
from scripts.helpers import get_temporary_password, require_tables

REQUIRED_COLUMNS = {"roll_number", "full_name", "email", "section_name"}
MAX_ROWS = 2000


def read_csv(path: Path) -> list[tuple[int, dict]]:
    """Read the file and return (line_number, row) pairs."""
    try:
        # utf-8-sig also handles the hidden marker that Excel may add.
        with path.open(newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            headers = [name.strip().lower() for name in reader.fieldnames or []]
            if len(headers) != len(REQUIRED_COLUMNS) or set(headers) != REQUIRED_COLUMNS:
                raise ValueError(
                    "The first line must have exactly these columns: "
                    "roll_number,full_name,email,section_name"
                )
            reader.fieldnames = headers
            rows = [(reader.line_num, row) for row in reader]
    except FileNotFoundError:
        raise ValueError(f"File not found: {path}")
    except UnicodeDecodeError:
        raise ValueError("Save the file as 'CSV UTF-8' and try again.")
    except (OSError, csv.Error) as error:
        raise ValueError(f"Could not read the file: {error}")

    if not rows:
        raise ValueError("The file has no student rows.")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"The file has more than {MAX_ROWS} rows.")
    return rows


def parse_row(row: dict) -> StudentInput:
    """Check one CSV row and turn it into a StudentInput."""
    # DictReader uses the key None for extra values and None for missing ones.
    if None in row or None in row.values():
        raise ValueError("Wrong number of values (expected 4).")
    try:
        return StudentInput(**row)
    except ValidationError as error:
        problems = [f"{item['loc'][0]}: {item['msg']}" for item in error.errors()]
        raise ValueError("; ".join(problems))


def import_students(college_code: str, rows: list, password: str) -> int:
    """Save all rows in one transaction and return how many were saved."""
    with SessionLocal() as session, session.begin():
        college = session.scalar(
            select(College).where(College.code == college_code.strip().upper())
        )
        if college is None:
            raise ValueError(f"No college has the code {college_code}.")

        errors = []
        for line_number, row in rows:
            try:
                # college.id comes from the command, never from the CSV file.
                create_student(session, college.id, parse_row(row), password)
            except ValueError as error:
                errors.append(f"Line {line_number}: {error}")

        if errors:
            # Raising inside session.begin() undoes every insert above.
            raise ValueError("\n".join(errors))

    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a student roster.")
    parser.add_argument("--college-code", required=True, help="Example: GFDC")
    parser.add_argument("--file", required=True, type=Path, help="Path to CSV")
    args = parser.parse_args()

    require_tables()
    try:
        rows = read_csv(args.file)
        password = get_temporary_password()
        count = import_students(args.college_code, rows, password)
    except ValueError as error:
        raise SystemExit(f"Import failed. Nothing was saved.\n{error}")
    except SQLAlchemyError as error:
        raise SystemExit(f"Database error. Nothing was saved.\n{error}")
    print(f"Imported {count} students.")


if __name__ == "__main__":
    main()
