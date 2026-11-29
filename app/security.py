"""Password hashing with bcrypt. Plain passwords are never stored."""

import bcrypt

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72  # bcrypt cannot use more than 72 bytes.


def validate_password(password: str) -> None:
    """Raise ValueError if the password is not acceptable."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must have at least {MIN_PASSWORD_LENGTH} characters."
        )
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes.")
    if not password.strip():
        raise ValueError("Password cannot be only spaces.")


def hash_password(password: str) -> str:
    """Turn a plain password into a salted bcrypt hash."""
    validate_password(password)
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Return True if the password matches the stored hash."""
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(password_bytes, password_hash.encode("utf-8"))
    except ValueError:  # The stored hash is damaged or not a bcrypt hash.
        return False
