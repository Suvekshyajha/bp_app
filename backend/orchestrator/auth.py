import hashlib
import logging
import os
import secrets
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, object_session

import login_cache
from database import get_db
from models import AccountDeletion, AdminUser, BlockedUser, PasswordReset, SessionDetail, User, UserSession

load_dotenv()

logger = logging.getLogger(__name__)


# ---------- Settings ----------

SESSION_COOKIE_NAME = "session_id"

# How long a login lasts
SESSION_MINUTES = int(os.getenv("SESSION_MINUTES", "12"))  # Default is 12 minutes

# The longest a login can last, however active it is
SESSION_MAX_HOURS = float(os.getenv("SESSION_MAX_HOURS", "24"))

# Local (http):                   COOKIE_SECURE=false  COOKIE_SAMESITE=lax
# Deployed, frontend and API on
# different sites (Vercel+Render): COOKIE_SECURE=true   COOKIE_SAMESITE=none
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "lax").lower()

if COOKIE_SAMESITE not in ("lax", "strict", "none"):
    raise ValueError("COOKIE_SAMESITE must be lax, strict or none")

if COOKIE_SAMESITE == "none" and not COOKIE_SECURE:
    raise ValueError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true")

# The cookie outlives the login on purpose: the real 12-minute limit lives in
# the database (UserSession.expires_at) and moves forward while the app is used.
COOKIE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60

# Frontend addresses allowed to call the API (used for CORS and Origin checks)
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]


# ---------- Passwords ----------

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


# Checked when a login names no account, so that answer takes as long as a
# wrong password and does not show which emails are registered
DUMMY_PASSWORD_HASH = password_hash.hash(secrets.token_urlsafe(32))


# ---------- Sessions ----------

def _now() -> datetime:
    # Naive UTC, so it works the same in SQLite and Postgres
    return datetime.now(timezone.utc).replace(tzinfo=None)


@contextmanager
def side_work(db: Session, what: str):
    """For notes made beside what the user asked for (devices, security history). By then a login or a new
    password has taken effect, so a database error here is logged and never becomes the answer."""

    try:
        yield
    except SQLAlchemyError as error:
        db.rollback()
        logger.warning("%s not saved: %s", what, type(error).__name__)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, user_id: str, device: str = "Unknown device") -> str:
    """Create a new session and return the value to put in the cookie. `device`: its name on the account page."""

    # Remove this user's old, expired sessions
    db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.expires_at < _now(),
    ).delete()
    # ...and what was shown about sessions that are gone, however they ended
    db.query(SessionDetail).filter(
        SessionDetail.user_id == user_id,
        SessionDetail.session_id.not_in(select(UserSession.id).where(UserSession.user_id == user_id)),
    ).delete(synchronize_session=False)

    token = secrets.token_urlsafe(32)

    db.add(UserSession(
        id=_hash_token(token),
        user_id=user_id,
        expires_at=_now() + timedelta(minutes=SESSION_MINUTES),
    ))
    db.add(SessionDetail(session_id=_hash_token(token), user_id=user_id, public_id=str(uuid.uuid4()), device=device))
    db.commit()

    return token


def get_session_user_id(db: Session, token: str | None) -> str | None:
    """Return the user id for a cookie value, or None if it is not valid."""

    if not token:
        return None

    session = db.query(UserSession).filter(
        UserSession.id == _hash_token(token)
    ).first()

    if not session:
        return None

    now = _now()
    created = session.created_at
    too_old = created is not None and (
        created.replace(tzinfo=None) < now - timedelta(hours=SESSION_MAX_HOURS)
    )

    if session.expires_at < now or too_old:
        db.delete(session)
        db.commit()
        return None

    # A blocked account has no session, even one that was left open
    if is_blocked(db, session.user_id):
        return None

    return session.user_id


def is_blocked(db: Session, user_id: str) -> bool:
    """True if an administrator has blocked this account, or its user is deleting it."""

    return any(
        db.query(model.user_id).filter(model.user_id == user_id).first() is not None
        for model in (BlockedUser, AccountDeletion)
    )


def must_change_password(db: Session, user_id: str) -> bool:
    """True if an administrator reset this account's password: it must choose a new one first."""

    return db.query(PasswordReset.user_id).filter(PasswordReset.user_id == user_id).first() is not None


def extend_session(db: Session, token: str | None) -> None:
    """Restart the clock: the session now lasts SESSION_MINUTES from this moment.

    Called on chat messages and signed-in requests, so an active user stays
    logged in and only someone idle for SESSION_MINUTES gets logged out.
    """

    if not token:
        return

    db.query(UserSession).filter(
        UserSession.id == _hash_token(token)
    ).update({
        "expires_at": _now() + timedelta(minutes=SESSION_MINUTES),
    })
    db.commit()


def keep_session(db: Session, token: str | None) -> None:
    """extend_session, but written at most about once a minute: most requests
    arrive close together and need no write."""

    due = _now() + timedelta(minutes=SESSION_MINUTES - 1)

    db.query(UserSession).filter(
        UserSession.id == _hash_token(token or ""),
        UserSession.expires_at < due,
    ).update({"expires_at": _now() + timedelta(minutes=SESSION_MINUTES)})

    # Also when nothing changed: an UPDATE takes SQLite's only write lock, and a request that asks the
    # model would keep it for minutes, while every login fails
    db.commit()


def end_all_sessions(db: Session, user_id: str) -> int:
    """Delete every session of this user, on every device. Returns how many there were
    (used when the password changes: the caller then starts one new session)."""

    ended = db.query(UserSession).filter(UserSession.user_id == user_id).delete()
    db.commit()
    login_cache.end_user(user_id)

    return ended


def delete_session(db: Session, token: str | None) -> None:
    if not token:
        return

    db.query(UserSession).filter(
        UserSession.id == _hash_token(token)
    ).delete()
    db.commit()
    login_cache.end_session(_hash_token(token))


# ---------- Cookie ----------

def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE_SECONDS,  # the server decides when a login ends
        httponly=True,  # JavaScript cannot read it
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    _partition_cross_site_cookie(response)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite=COOKIE_SAMESITE,
    )
    # A partitioned cookie is only removed by a partitioned one
    _partition_cross_site_cookie(response)


def _partition_cross_site_cookie(response: Response) -> None:
    """Add `Partitioned` to the cookie that was just set, when the frontend is
    on another site (COOKIE_SAMESITE=none).

    Browsers that block third-party cookies (private windows, for example)
    still accept a partitioned one. It is only sent while the visitor is on
    the same website that logged in.
    """

    if COOKIE_SAMESITE != "none":
        return

    # Added by hand: set_cookie(partitioned=True) needs Python 3.14
    name, value = response.raw_headers[-1]

    if name == b"set-cookie":
        response.raw_headers[-1] = (name, value + b"; Partitioned")


# ---------- Current user (for REST routes) ----------

def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    session_id = _hash_token(token or "")
    # Found there: this login was checked and extended a moment ago
    remembered = login_cache.user_of(session_id) if token else None
    user_id = remembered or get_session_user_id(db, token)

    if user_id and not remembered:
        keep_session(db, token)

    user = (
        db.query(User).filter(User.id == user_id).first()
        if user_id
        else None
    )

    if not user:
        raise HTTPException(status_code=401, detail="Not logged in.")

    # For the one log line main.py writes when the request fails
    request.state.user_id = user.id

    if remembered:
        return user

    # After an administrator's reset only these work, until the user has chosen a new password
    allowed_anyway = request.url.path in PASSWORD_RESET_ALLOWED_PATHS

    if allowed_anyway and not login_cache.on():
        return user

    if must_change_password(db, user.id):
        if not allowed_anyway:
            raise HTTPException(status_code=403, detail="You must change your password first.")
    else:
        # Never past the end of the login: keep_session leaves at least this much of it
        login_cache.remember(session_id, user.id, (SESSION_MINUTES - 1) * 60)

    return user


PASSWORD_RESET_ALLOWED_PATHS = {"/api/me", "/api/change-password"}


# ---------- Administrators ----------

def warn_about_admin_emails() -> None:
    """ADMIN_EMAILS used to name the administrators, but signing up does not prove who owns an address."""

    if os.getenv("ADMIN_EMAILS", "").strip():
        logger.warning("ADMIN_EMAILS is no longer used. Run: python make_admin.py <email>")


def is_admin(user: User) -> bool:
    """True if make_admin.py made this account an administrator. The e-mail address plays no part."""

    db = object_session(user)

    return db is not None and db.get(AdminUser, user.id) is not None


def require_admin(user: User = Depends(get_current_user)) -> User:
    """For the /api/admin routes. Anyone else gets the answer a page that does not exist would give."""

    if not is_admin(user):
        raise HTTPException(status_code=404, detail="Not found.")

    return user