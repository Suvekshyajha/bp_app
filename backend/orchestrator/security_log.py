"""The security history of an account: a kind from a fixed list, the time and the device in words. Nothing a
user typed, no address and no session id is in it. The user is told of the important ones by mail."""

import uuid
from datetime import timedelta

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

import email_checks
import mailer
from auth import _now, side_work
from models import SecurityEvent, User

KEEP_EVENTS = 50
KEEP_DAYS = 90

KINDS = {
    "new_device", "password_changed", "password_reset", "password_reset_by_admin", "device_signed_out",
    "others_signed_out", "email_confirmed", "data_downloaded",
}


def record(db: Session, user_id: str, kind: str, device: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"unknown kind of security event: {kind}")

    with side_work(db, "Security event"):
        now = _now()
        mine = db.query(SecurityEvent).filter(SecurityEvent.user_id == user_id)
        mine.filter(SecurityEvent.at < now - timedelta(days=KEEP_DAYS)).delete(synchronize_session=False)
        db.add(SecurityEvent(id=str(uuid.uuid4()), user_id=user_id, kind=kind, device=device, at=now))
        db.flush()

        for old in mine.order_by(SecurityEvent.at.desc()).offset(KEEP_EVENTS).all():
            db.delete(old)

        db.commit()


def tell(db: Session, user: User, kind: str, device: str, background: BackgroundTasks) -> None:
    """record(), and a mail after the answer is sent. No mail to an address nobody has confirmed."""

    record(db, user.id, kind, device)

    with side_work(db, "Security notice"):
        if not email_checks.pending(db, user.id):
            now = _now()
            background.add_task(mailer.send_notice, user.email, kind, device, f"{now.day} {now:%B %Y, %H:%M} UTC")


def listed(db: Session, user_id: str) -> list[dict]:
    rows = db.query(SecurityEvent).filter(
        SecurityEvent.user_id == user_id, SecurityEvent.at >= _now() - timedelta(days=KEEP_DAYS),
    ).order_by(SecurityEvent.at.desc()).limit(KEEP_EVENTS).all()

    return [
        {"id": row.id, "kind": row.kind, "device": row.device, "at": row.at.isoformat(timespec="seconds") + "Z"}
        for row in rows
    ]
