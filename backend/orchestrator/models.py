from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    String,
    ForeignKey,
)

from common.database import UTCDateTime
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, index=True)
    username = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)


class UserSession(Base):
    """A logged-in browser session.

    The browser holds a random value in an HttpOnly cookie.
    Only its SHA-256 hash is stored here, so a leaked database
    cannot be used to log in.
    """

    __tablename__ = "sessions"

    id = Column(String, primary_key=True)  # sha256 of the cookie value
    user_id = Column(
        String,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    created_at = Column(
        UTCDateTime,
        default=lambda: datetime.now(timezone.utc),
    )
    expires_at = Column(UTCDateTime, nullable=False)


class BlockedUser(Base):
    """An account an administrator has blocked. Its sessions are ended, and it cannot log in or chat.

    A table of its own, not a column of `users`: new tables are made at start-up, while a new column
    would need a migration this service does not have.
    """

    __tablename__ = "blocked_users"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    blocked_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class AdminUser(Base):
    """An account that is an administrator. Rows are written only by make_admin.py, run on the server:
    nothing a visitor can type (an e-mail address, for example) makes anyone an administrator."""

    __tablename__ = "admin_users"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    granted_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class PasswordReset(Base):
    """The account's password was reset by an administrator: the user must choose a new one before
    anything else. Removed when they do."""

    __tablename__ = "password_resets"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    reset_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class PasswordResetToken(Base):
    """A "forgot password" link that was e-mailed. Only the SHA-256 hash of the secret is stored, so a leaked
    database cannot be used to take over an account. One per account (a new request replaces the old one),
    and it is removed when it is used."""

    __tablename__ = "password_reset_tokens"

    token_hash = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    expires_at = Column(UTCDateTime, nullable=False)


class EmailCheck(Base):
    """The account's e-mail address is not confirmed yet. Removed when it is, so an account without a row
    (every one made before this existed) counts as confirmed. The link's secret is stored only as a hash;
    an expired link leaves the row, because the address is still not confirmed."""

    __tablename__ = "email_checks"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    token_hash = Column(String, unique=True, nullable=False)
    expires_at = Column(UTCDateTime, nullable=False)


class SessionDetail(Base):
    """What the account page shows about a login: the browser and system in words, never an address. The
    session's own id (the hash of its cookie) is never sent to a browser; `public_id` stands for it."""

    __tablename__ = "session_details"

    session_id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    public_id = Column(String, unique=True, nullable=False)
    device = Column(String, nullable=False)


class KnownDevice(Base):
    """A browser that has logged in to this account before. It holds a random value in an HttpOnly cookie of
    its own; only the hash is here. It gives no access: it only decides whether a login is from a new device."""

    __tablename__ = "known_devices"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    device_hash = Column(String, primary_key=True)
    last_login = Column(UTCDateTime, nullable=False)


class SecurityEvent(Base):
    """One line of an account's security history. `kind` is from the fixed list in security_log.py."""

    __tablename__ = "security_events"

    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    device = Column(String, nullable=False)
    at = Column(UTCDateTime, nullable=False)


class AccountDeletion(Base):
    """An account that is being deleted (see account_delete.py): it can no longer be used, and the other services
    still have to erase it. The row goes last, with the user."""

    __tablename__ = "account_deletions"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    requested_at = Column(UTCDateTime, nullable=False)
    erased_at = Column(UTCDateTime, nullable=True)  # when every service had erased it the first time


class QualityReview(Base):
    """An administrator's own judgement of one answer of a quality run (quality_reviews.py). The run itself is a
    file, and every question in it is invented; each answer here is yes, partly or no, never free text."""

    __tablename__ = "quality_reviews"

    run_id = Column(String, primary_key=True)
    question_id = Column(String, primary_key=True)
    admin_id = Column(String, ForeignKey("users.id"), primary_key=True)
    correct = Column(String, nullable=False)
    grounded = Column(String, nullable=False)
    relevant = Column(String, nullable=False)
    found = Column(String, nullable=False)
    at = Column(UTCDateTime, nullable=False)


class Invite(Base):
    """An address an administrator invited and that has no account yet (see invites.py). The row goes when the
    account is made. Only a hash of the link's secret is kept."""

    __tablename__ = "invites"

    id = Column(String, primary_key=True)
    email = Column(String, unique=True, nullable=False)
    token_hash = Column(String, unique=True, nullable=False)
    admin_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    expires_at = Column(UTCDateTime, nullable=False)
