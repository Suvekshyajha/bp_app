"""The links in "forgot password" e-mails: made, found and spent.

The secret is 256 random bits and is only ever in the e-mail: the database holds its SHA-256 hash. The link
puts it after a `#`, which a browser never sends to any server, so it is in no access log and no Referer.
"""

import hashlib
import os
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from auth import _now
from models import PasswordResetToken

DEFAULT_MINUTES = 30


def valid_minutes() -> int:
    try:
        return max(1, int(os.getenv("RESET_LINK_MINUTES", str(DEFAULT_MINUTES))))
    except ValueError:
        return DEFAULT_MINUTES


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def app_url() -> str:
    """Where the website is, for the link in the mail (APP_URL, else the local development address)."""

    return os.getenv("APP_URL", "http://localhost:5173").strip().rstrip("/")


def link(token: str) -> str:
    return f"{app_url()}/reset-password#token={token}"


def issue(db: Session, user_id: str) -> str:
    """A new secret for this account. Any earlier link of the account stops working, and so does every
    expired link of anyone (cleaned here, so no separate job is needed)."""

    now = _now()

    db.query(PasswordResetToken).filter(
        (PasswordResetToken.user_id == user_id) | (PasswordResetToken.expires_at < now)
    ).delete(synchronize_session=False)

    token = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(
        token_hash=hash_token(token),
        user_id=user_id,
        expires_at=now + timedelta(minutes=valid_minutes()),
    ))
    db.commit()

    return token


def find(db: Session, token: str) -> str | None:
    """The user id a still-valid link belongs to, or None."""

    row = db.get(PasswordResetToken, hash_token(token))

    if row is None or row.expires_at < _now():
        return None

    return row.user_id


def spend(db: Session, user_id: str) -> None:
    """Remove every link of this account (the one used and any other)."""

    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user_id).delete(synchronize_session=False)
