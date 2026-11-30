"""Automated tests for CampusVoice.

Configure process-wide test settings before importing app modules. Streamlit's
AppTest executes the app in this same process, so it must never inherit a
developer's local database URL or require a production secret.
"""

import atexit
import os
import tempfile
from pathlib import Path

_TEST_DATABASE_DIR = tempfile.TemporaryDirectory(prefix="campusvoice-tests-")
_TEST_DATABASE_PATH = Path(_TEST_DATABASE_DIR.name) / "campusvoice.db"

# Deliberately override any developer or CI values so tests always use their
# own isolated database and a non-production password.
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DATABASE_PATH.as_posix()}"
os.environ["CAMPUSVOICE_PASSWORD"] = "CampusVoiceTestOnly!42"

# Load the application engine only after setting DATABASE_URL, then close its
# pooled SQLite connection before removing the temporary directory on exit.
from app.database import engine as _TEST_ENGINE  # noqa: E402


def _cleanup_test_database() -> None:
    _TEST_ENGINE.dispose()
    _TEST_DATABASE_DIR.cleanup()


atexit.register(_cleanup_test_database)
