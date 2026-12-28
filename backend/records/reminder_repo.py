"""The user's reminders: a text, a time in their time zone, and how often it repeats (see date_rules.py).

`claim_due` is the only place where a reminder goes off. It moves the reminder on with an UPDATE that names the time
it saw, so of two callers (or a call repeated after a restart) one gets it. What went off stays "due" until
the user has seen it, whether or not anything could be sent to them. The text is encrypted; nothing here logs it.
"""

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

import date_rules
from database import SessionLocal
from models import Reminder

logger = logging.getLogger(__name__)

MAX_REMINDERS_PER_USER = 100
MAX_CLAIMED = 20
LATE_AFTER = timedelta(minutes=10)


class TooMany(Exception):
    pass


class AlreadyOver(Exception):
    """The time has passed and it does not repeat."""


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dict(row: Reminder) -> dict:
    return {
        "id": row.id, "user_id": row.user_id, "text": row.text, "day": row.start_on, "time": row.at_time,
        "zone": row.zone, "repeat": row.repeat, "email": bool(row.email), "next_at": row.next_at,
        "due_at": row.due_at, "late": bool(row.late), "seen": bool(row.seen),
    }


def _mine(db, user_id: str):
    return db.query(Reminder).filter(Reminder.user_id == user_id)


def save(user_id: str, reminder_id: str, text: str, day: date, at: str, zone: str, repeat: str, email: bool) -> dict | None:
    """Add a reminder, or change it when the id is the user's already. None when the id is someone else's.
    Raises TooMany or AlreadyOver. The values are checked by the caller (servicer)."""

    values = {"text": text, "start_on": day, "at_time": at, "zone": zone, "repeat": repeat, "email": email}

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(Reminder.id == reminder_id).first()

        # A save that is sent again must not bring back what has gone off since
        if row is not None and all(getattr(row, key) == value for key, value in values.items()):
            return _dict(row)

        next_at = date_rules.next_moment(repeat, day, date_rules.clock(at), date_rules.zone(zone), _now())

        if next_at is None:
            raise AlreadyOver

        if row is None:
            if _mine(db, user_id).count() >= MAX_REMINDERS_PER_USER:
                raise TooMany

            row = Reminder(id=reminder_id, user_id=user_id)
            db.add(row)

        for key, value in values.items():
            setattr(row, key, value)

        row.next_at, row.due_at, row.late, row.seen = next_at, None, False, True

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None

        return _dict(row)


def list_all(user_id: str) -> list[dict]:
    """What is still to come, the next one first, then what is over, the newest first."""

    with SessionLocal() as db:
        found = [_dict(row) for row in _mine(db, user_id).all()]

    coming = sorted((item for item in found if item["next_at"]), key=lambda item: (item["next_at"], item["id"]))
    over = sorted((item for item in found if not item["next_at"]), key=lambda item: (item["due_at"], item["id"]), reverse=True)

    return coming + over


def delete(user_id: str, reminder_id: str) -> bool:
    with SessionLocal() as db:
        gone = _mine(db, user_id).filter(Reminder.id == reminder_id).delete(synchronize_session=False)
        db.commit()

        return bool(gone)


def mark_seen(user_id: str, reminder_id: str, due_at: datetime) -> bool:
    """The user has seen this one going off. Names the time they saw, so one that went off again stays due."""

    with SessionLocal() as db:
        changed = _mine(db, user_id).filter(Reminder.id == reminder_id, Reminder.due_at == due_at).update(
            {"seen": True}, synchronize_session=False,
        )
        db.commit()

        return bool(changed)


def _text(db, reminder_id: str) -> str:
    """Empty when it cannot be decrypted (a key that is gone): the reminder has gone off all the same."""

    try:
        return db.query(Reminder.text).filter(Reminder.id == reminder_id).scalar() or ""
    except Exception:
        logger.exception("The text of reminder %s cannot be read", reminder_id)
        return ""


def _following(row, now: datetime) -> datetime | None:
    if row.repeat == "none":
        return None

    try:
        return date_rules.next_moment(row.repeat, row.start_on, date_rules.clock(row.at_time), date_rules.zone(row.zone), now)
    except Exception:  # it goes off once more and ends, instead of standing in the way of all others for ever
        logger.exception("The next time of reminder %s cannot be worked out", row.id)
        return None


def claim_due(now: datetime | None = None) -> list[dict]:
    """Every user's reminders whose time has come, each given to one caller only; at most MAX_CLAIMED, so call it
    until it gives none. One that was missed several times goes off once, marked late, and goes on with its next
    time in the future. The rows are read without their text, so one that cannot be decrypted holds up nobody."""

    now = now or _now()
    claimed = []

    with SessionLocal() as db:
        rows = db.query(
            Reminder.id, Reminder.user_id, Reminder.start_on, Reminder.at_time, Reminder.zone, Reminder.repeat,
            Reminder.email, Reminder.next_at,
        ).filter(Reminder.next_at <= now).order_by(Reminder.next_at, Reminder.id).limit(MAX_CLAIMED).all()

        for row in rows:
            changes = {
                "next_at": _following(row, now), "due_at": row.next_at, "late": now - row.next_at > LATE_AFTER, "seen": False,
            }
            won = db.query(Reminder).filter(Reminder.id == row.id, Reminder.next_at == row.next_at).update(
                changes, synchronize_session=False,
            )

            if won:
                claimed.append({
                    "id": row.id, "user_id": row.user_id, "day": row.start_on, "time": row.at_time, "zone": row.zone,
                    "repeat": row.repeat, "email": bool(row.email), **changes,
                })

        db.commit()  # all of them together: quick, so the caller does not give up waiting for the answer

        for item in claimed:
            item["text"] = _text(db, item["id"])

    return claimed
