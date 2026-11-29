"""Daily Windows Task Scheduler entry point for due circular reminders."""
from app.database import SessionLocal
from app.reminder_services import run_due_reminders


def main() -> None:
    with SessionLocal.begin() as session:
        count = run_due_reminders(session)
    print(f"Created {count} reminder(s).")


if __name__ == "__main__":
    main()
