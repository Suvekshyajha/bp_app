"""Confirming that a new account's e-mail address is its owner's: the link, and who still has to open it.

Off unless EMAIL_VERIFICATION=true. The secret is made and kept as in reset_tokens.py: 256 random bits, only in
the e-mail, after a `#` that a browser sends to no server; the database holds its hash.
"""

import os
import secrets
from datetime import timedelta

from fastapi import BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

import mailer
import reset_tokens
from auth import _now, get_current_user
from database import get_db
from models import EmailCheck, User

HOURS = 24

# Shown as it is, by every page
VERIFY_FIRST = "Confirm your email address first: open the link we sent you."


def enabled() -> bool:
    return os.getenv("EMAIL_VERIFICATION", "false").strip().lower() == "true"


def require_mail_server() -> None:
    """Called at start-up. In production without a mail server nobody could ever confirm an address."""

    if enabled() and mailer.is_production() and not mailer.configured():
        raise RuntimeError("EMAIL_VERIFICATION=true needs a mail server: set SMTP_HOST (see .env.example).")


def link(token: str) -> str:
    return f"{reset_tokens.app_url()}/verify-email#token={token}"


def _expiry():
    return _now() + timedelta(hours=HOURS)


def add(db: Session, user_id: str) -> str:
    """Mark a new account's address as not confirmed and return the secret for its link. The caller commits it
    together with the account: an account without this row counts as confirmed."""

    token = secrets.token_urlsafe(32)
    db.add(EmailCheck(user_id=user_id, token_hash=reset_tokens.hash_token(token), expires_at=_expiry()))

    return token


def renew(db: Session, user_id: str) -> str | None:
    """A new secret for the link; the earlier link stops working. None if the address was confirmed meanwhile:
    this only changes a row and never makes one, so it cannot undo that."""

    token = secrets.token_urlsafe(32)
    changed = db.query(EmailCheck).filter(EmailCheck.user_id == user_id).update(
        {"token_hash": reset_tokens.hash_token(token), "expires_at": _expiry()}, synchronize_session=False,
    )
    db.commit()

    return token if changed else None


def verify(db: Session, token: str) -> str | None:
    """Spend a link: the user id whose address is now confirmed, or None if the link is not valid."""

    row = db.query(EmailCheck).filter(EmailCheck.token_hash == reset_tokens.hash_token(token)).first()

    if row is None or row.expires_at < _now():
        return None

    user_id = row.user_id
    confirm(db, user_id)
    db.commit()

    return user_id


def confirm(db: Session, user_id: str) -> None:
    """The address is proven. The caller commits."""

    db.query(EmailCheck).filter(EmailCheck.user_id == user_id).delete(synchronize_session=False)


def pending(db: Session, user_id: str) -> bool:
    """True if this account still has to confirm its address. Always False while the setting is off."""

    return enabled() and db.query(EmailCheck.user_id).filter(EmailCheck.user_id == user_id).first() is not None


def send_link(email: str, token: str, background: BackgroundTasks) -> None:
    """Mail the link, after the answer is sent, so a slow mail server holds nobody up."""

    background.add_task(mailer.send_verification, email, link(token), HOURS)


def verified_only(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """For the routes that ask an AI provider: refused until the address is confirmed."""

    if pending(db, user.id):
        raise HTTPException(status_code=403, detail=VERIFY_FIRST)
