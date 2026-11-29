"""Times are stored in UTC and shown in Indian Standard Time."""

from datetime import UTC, datetime, timedelta

INDIA_OFFSET = timedelta(hours=5, minutes=30)


def utc_now() -> datetime:
    """Current UTC time without time zone details, as SQLite stores it."""
    return datetime.now(UTC).replace(tzinfo=None)


def show_time(value: datetime) -> str:
    """Show a stored UTC time in Indian Standard Time."""
    return (value + INDIA_OFFSET).strftime("%d %b %Y, %I:%M %p IST")
