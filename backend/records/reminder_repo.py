"""The user's reminders: a text, a time in their time zone, and how often it repeats (see date_rules.py).

`claim_due` is the only place where a reminder goes off. It moves the reminder on with an UPDATE that names the time
it saw, so of two callers (or a call repeated after a restart) one gets it. What went off stays "due" until
the user has seen it, whether or not anything could be sent to them. The text is encrypted; nothing here logs it.
"""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

import date_rules
from database import SessionLocal
from models import Reminder

MAX_REMINDERS_PER_USER = 100
MAX_CLAIMED = 200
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


def claim_due(now: datetime | None = None) -> list[dict]:
    """Every user's reminders whose time has come, each given to one caller only. One that was missed several
    times goes off once, marked late, and goes on with its next time in the future."""

    now = now or _now()
    claimed = []

    with SessionLocal() as db:
        rows = db.query(Reminder).filter(Reminder.next_at <= now).order_by(Reminder.next_at).limit(MAX_CLAIMED).all()
        waiting = [_dict(row) for row in rows]

        for item in waiting:
            changes = {
                "next_at": None if item["repeat"] == "none" else date_rules.next_moment(
                    item["repeat"], item["day"], date_rules.clock(item["time"]), date_rules.zone(item["zone"]), now,
                ),
                "due_at": item["next_at"], "late": now - item["next_at"] > LATE_AFTER, "seen": False,
            }
            won = db.query(Reminder).filter(Reminder.id == item["id"], Reminder.next_at == item["next_at"]).update(
                changes, synchronize_session=False,
            )
            db.commit()

            if won:
                claimed.append({**item, **changes})

    return claimed
