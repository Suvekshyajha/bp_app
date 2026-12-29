"""The devices signed in to an account: named in words, listed, logged out, and recognised at the next login."""

import re
import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import Request, Response
from sqlalchemy.orm import Session

import auth
import login_cache
from models import KnownDevice, SessionDetail, UserSession

COOKIE_NAME = "device_id"
COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")  # what secrets.token_urlsafe(32) makes
REMEMBER_DAYS = 365
MAX_KNOWN = 20  # per account; the one not used for longest goes first

UNKNOWN = "Unknown device"

# The first one found counts: Edge and Opera also say "Chrome", and Chrome also says "Safari"
_BROWSERS = (
    ("Edg", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser/", "Samsung Internet"), ("Firefox/", "Firefox"), ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"),
)
_SYSTEMS = (
    ("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"), ("CrOS", "ChromeOS"),
    ("Macintosh", "Mac"), ("Linux", "Linux"),
)


def words(user_agent: str) -> str:
    """"Chrome on Windows". Only words from the lists above: nothing a browser sends is stored or shown."""

    browser = next((name for mark, name in _BROWSERS if mark in user_agent), "")
    system = next((name for mark, name in _SYSTEMS if mark in user_agent), "")

    return f"{browser} on {system}" if browser and system else browser or system or UNKNOWN


def of(request: Request) -> str:
    return words(request.headers.get("user-agent", ""))


# ---------- Recognising a device ----------

def recognise(db: Session, user_id: str, request: Request, response: Response) -> bool:
    """Remember the device of a login that succeeded. True if the account has not seen it before."""

    value = request.cookies.get(COOKIE_NAME, "")

    if not COOKIE_PATTERN.fullmatch(value):
        value = secrets.token_urlsafe(32)

    response.set_cookie(
        key=COOKIE_NAME,
        value=value,
        max_age=REMEMBER_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=auth.COOKIE_SECURE,
        samesite=auth.COOKIE_SAMESITE,
        path="/",
    )
    auth._partition_cross_site_cookie(response)

    new = False

    # Two logins at once may both try to add the device: the second one's error is caught here too
    with auth.side_work(db, "Known device"):
        now = auth._now()
        device_hash = auth._hash_token(value)
        mine = db.query(KnownDevice).filter(KnownDevice.user_id == user_id)
        mine.filter(KnownDevice.last_login < now - timedelta(days=REMEMBER_DAYS)).delete(synchronize_session=False)

        found = mine.filter(KnownDevice.device_hash == device_hash).first()

        if found:
            found.last_login = now
        else:
            db.add(KnownDevice(user_id=user_id, device_hash=device_hash, last_login=now))

        db.flush()

        for old in mine.order_by(KnownDevice.last_login.desc()).offset(MAX_KNOWN).all():
            db.delete(old)

        db.commit()
        new = found is None

    return new


# ---------- The list on the account page ----------

def _utc(moment: datetime) -> str:
    return moment.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def listed(db: Session, user_id: str, token: str | None) -> list[dict]:
    """The open sessions, this browser's first, then the one used last."""

    now = auth._now()
    current = auth._hash_token(token or "")
    sessions = db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.expires_at >= now,
        UserSession.created_at >= now - timedelta(hours=auth.SESSION_MAX_HOURS),
    ).all()
    details = {row.session_id: row for row in db.query(SessionDetail).filter(SessionDetail.user_id == user_id).all()}

    # A login from before this table existed has no row yet
    for session in sessions:
        if session.id not in details:
            details[session.id] = SessionDetail(
                session_id=session.id, user_id=user_id, public_id=str(uuid.uuid4()), device=UNKNOWN,
            )
            db.add(details[session.id])

    sessions.sort(key=lambda session: (session.id == current, session.expires_at), reverse=True)

    # Read before the commit: a session may end at any moment, and after it the rows are looked up again
    found = [
        {
            "id": details[session.id].public_id,
            "device": details[session.id].device,
            "signed_in": _utc(session.created_at),
            # Every use moves the end of a session forward, so the end tells when it was last used
            "last_used": _utc(session.expires_at - timedelta(minutes=auth.SESSION_MINUTES)),
            "current": session.id == current,
        }
        for session in sessions
    ]

    with auth.side_work(db, "Session detail"):
        db.commit()

    return found


def end(db: Session, user_id: str, public_id: str) -> str | None:
    """Log one device out. Its name, or None if this account has no such device."""

    detail = db.query(SessionDetail).filter(
        SessionDetail.user_id == user_id, SessionDetail.public_id == public_id,
    ).first()

    if detail is None:
        return None

    name = detail.device
    ended = db.query(UserSession).filter(UserSession.id == detail.session_id, UserSession.user_id == user_id).delete()
    session_id = detail.session_id
    db.delete(detail)
    db.commit()
    login_cache.end_session(session_id)

    return name if ended else None


def end_others(db: Session, user_id: str, token: str | None) -> int:
    """Log out every device but this one. Returns how many there were."""

    current = auth._hash_token(token or "")
    now = auth._now()
    others = db.query(UserSession).filter(UserSession.user_id == user_id, UserSession.id != current)
    count = others.filter(UserSession.expires_at >= now).count()
    others.delete(synchronize_session=False)
    db.query(SessionDetail).filter(
        SessionDetail.user_id == user_id, SessionDetail.session_id != current,
    ).delete(synchronize_session=False)
    db.commit()
    login_cache.end_user(user_id)  # this one too: it is only looked up in the database for a while

    return count
