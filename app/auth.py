"""Login and permission checks.

This file has no Streamlit code, so a FastAPI backend can reuse it later.
"""

import secrets
from dataclasses import dataclass
from functools import cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import College, User, UserRole
from app.security import hash_password, verify_password


@dataclass(frozen=True)
class CurrentUser:
    """Safe details of a logged-in user. It holds no password or hash."""

    user_id: int
    college_id: int
    college_name: str
    full_name: str
    email: str
    role: UserRole


class PermissionDeniedError(Exception):
    """Raised when a user tries something they are not allowed to do."""


def _user_query():
    """Select each user together with the college they belong to."""
    return select(User, College).join(College, College.id == User.college_id)


def _to_current_user(user: User, college: College) -> CurrentUser:
    return CurrentUser(
        user_id=user.id,
        college_id=college.id,
        college_name=college.name,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
    )


@cache
def _dummy_hash() -> str:
    """A throwaway hash, so unknown emails take about as long as known ones."""
    return hash_password(secrets.token_urlsafe(24))


def authenticate(
    session: Session, college_code: str, email: str, password: str
) -> CurrentUser | None:
    """Return the user if the login details are correct, otherwise None.

    Every kind of failure returns None, so an attacker cannot find out
    which emails exist or which accounts are inactive.
    """
    query = _user_query().where(
        College.code == college_code.strip().upper(),
        User.email == email.strip().lower(),
    )
    row = session.execute(query).first()
    if row is None:
        verify_password(password, _dummy_hash())
        return None

    user, college = row
    if not verify_password(password, user.password_hash):
        return None
    if not user.is_active:
        return None
    return _to_current_user(user, college)


def get_current_user(
    session: Session, user_id: int, college_id: int
) -> CurrentUser | None:
    """Reload an active user from the database, limited to one college."""
    query = _user_query().where(
        User.id == user_id,
        User.college_id == college_id,
        User.is_active.is_(True),
    )
    row = session.execute(query).first()
    if row is None:
        return None
    return _to_current_user(*row)


def require_role(
    session: Session, actor: CurrentUser | None, *allowed_roles: UserRole
) -> CurrentUser:
    """Check the actor against the database and return the fresh details.

    The role stored in "actor" is not trusted: the database decides.
    """
    user = None
    if actor is not None:
        user = get_current_user(session, actor.user_id, actor.college_id)
    if user is None or user.role not in allowed_roles:
        raise PermissionDeniedError("You do not have permission to do this.")
    return user
