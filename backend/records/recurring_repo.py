"""What the user pays again and again (rent, a subscription): a rule that adds a record on its days (date_rules.py).

`add_due` is the only place where a rule adds something. A record's id is worked out from the rule and the day, so a
day can never be added twice, however often it is called or by how many. A record the user deleted stays deleted:
the rule has moved on by then. Changing a rule, or going on after a pause, never adds a day that lies behind.
"""

import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy.exc import IntegrityError

import date_rules
import tracker_lists
import tracker_repo
from database import SessionLocal
from models import Recurring, TrackerRecord

logger = logging.getLogger(__name__)

MAX_RULES_PER_USER = 50
MAX_RULES_AT_ONCE = 200
MAX_DAYS_AT_ONCE = 31  # of one rule; the rest at the next call
RETRY_AFTER = timedelta(hours=1)
FULL = "full"  # why a rule paused itself: the user has as many records as fit


class TooMany(Exception):
    pass


class NeverDue(Exception):
    """No day is left between now and the end of the rule."""


class NoList(Exception):
    """Not one of the user's spending lists."""


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _today(zone: str, now: datetime) -> date:
    return now.replace(tzinfo=timezone.utc).astimezone(date_rules.zone(zone)).date()


def _mine(db, user_id: str):
    return db.query(Recurring).filter(Recurring.user_id == user_id)


def _dict(row: Recurring) -> dict:
    return {
        "id": row.id, "user_id": row.user_id, "list_id": row.list_id, "amount": row.amount, "unit": row.unit,
        "category": row.category, "repeat": row.repeat, "start": row.start_on, "end": row.end_on, "zone": row.zone,
        "paused": bool(row.paused), "stopped": row.stopped or "", "next": row.next_on,
    }


def _next(repeat: str, start: date, end: date | None, from_day: date) -> date | None:
    found = date_rules.next_day(repeat, start, from_day)

    return None if found is None or (end and found > end) else found


def _due_at(day: date | None, zone: str) -> datetime | None:
    """The day begins where the user is."""

    return date_rules.moment(day, time(0, 0), date_rules.zone(zone)) if day else None


def save(
    user_id: str, rule_id: str, *, list_id: str, amount: Decimal, unit: str, category: str, repeat: str, start: date,
    end: date | None, zone: str, paused: bool,
) -> dict | None:
    """Add a rule, or change it from now on. None when the id is someone else's. Raises TooMany, NeverDue or
    NoList. The values are checked by the caller (servicer)."""

    values = {
        "list_id": list_id, "amount": str(amount), "unit": unit, "category": category, "repeat": repeat,
        "start_on": start, "end_on": end, "zone": zone, "paused": paused,
    }

    with SessionLocal() as db:
        if tracker_lists.kind_of(db, user_id, list_id) != "spending":
            raise NoList

        row = _mine(db, user_id).filter(Recurring.id == rule_id).first()

        if row is None and _mine(db, user_id).count() >= MAX_RULES_PER_USER:
            raise TooMany

        # From today on, and never a day this rule has already added
        first = _today(zone, _now())

        if row is not None and row.last_on:
            first = max(first, row.last_on + timedelta(days=1))

        next_on = _next(repeat, start, end, first)

        # One that is over can still be paused or renamed; a new one with nothing to add is a mistake
        if next_on is None and row is None:
            raise NeverDue

        if row is None:
            row = Recurring(id=rule_id, user_id=user_id)
            db.add(row)

        for key, value in values.items():
            setattr(row, key, value)

        row.stopped = None
        row.next_on, row.next_at = next_on, _due_at(next_on, zone)

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None

        return _dict(row)


def list_all(user_id: str) -> list[dict]:
    """The next one first; what is over comes last."""

    with SessionLocal() as db:
        found = [_dict(row) for row in _mine(db, user_id).all()]

    return sorted(found, key=lambda item: (item["next"] is None, item["next"] or item["start"], item["id"]))


def delete(user_id: str, rule_id: str) -> bool:
    """The rule only: what it added are the user's records like any other."""

    with SessionLocal() as db:
        gone = _mine(db, user_id).filter(Recurring.id == rule_id).delete(synchronize_session=False)
        db.commit()

        return bool(gone)


def _record_id(rule_id: str, day: date) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"recurring:{rule_id}:{day.isoformat()}"))


def _exists(record_id: str) -> bool:
    with SessionLocal() as db:
        return db.get(TrackerRecord, record_id) is not None


def _add(rule: dict, now: datetime) -> tuple[int, dict]:
    """Add the days of one rule that have come. Returns how many, and what changes in the rule."""

    today = _today(rule["zone"], now)
    day, added, changes = rule["next"], 0, {}

    for _ in range(MAX_DAYS_AT_ONCE):
        if day is None or day > today:
            break

        record_id = _record_id(rule["id"], day)
        saved = tracker_repo.save_record(
            rule["user_id"], record_id, Decimal(rule["amount"]), rule["unit"], rule["category"], day, "", "",
            list_id=rule["list_id"],
        )

        # Not saved and not there: no room. It waits for the user instead of dropping what they pay
        if not saved and not _exists(record_id):
            changes.update(paused=True, stopped=FULL)
            break

        added += saved
        changes["last_on"] = day
        day = _next(rule["repeat"], rule["start"], rule["end"], day + timedelta(days=1))

    return added, {**changes, "next_on": day, "next_at": _due_at(day, rule["zone"])}


def _add_one(rule_id: str, now: datetime) -> str | None:
    """Work off one rule. Returns whose records changed, if any."""

    with SessionLocal() as db:
        row = db.get(Recurring, rule_id)

        if row is None or row.paused or row.next_on is None:
            return None

        rule = _dict(row)

    added, changes = _add(rule, now)

    with SessionLocal() as db:
        # Only if nobody moved or changed it meanwhile: a change by the user wins
        db.query(Recurring).filter(
            Recurring.id == rule_id, Recurring.next_on == rule["next"], Recurring.paused.is_(False),
        ).update(changes, synchronize_session=False)
        db.commit()

    return rule["user_id"] if added or changes.get("stopped") else None


def add_due(now: datetime | None = None) -> list[str]:
    """Add what is due for every user. Returns whose records changed. A rule that fails (a key that is gone) is
    tried again later and holds up nobody else's; its day is not skipped."""

    now = now or _now()

    with SessionLocal() as db:
        waiting = [row.id for row in (
            db.query(Recurring.id).filter(Recurring.next_at <= now, Recurring.paused.is_(False))
            .order_by(Recurring.next_at, Recurring.id).limit(MAX_RULES_AT_ONCE)
        )]

    changed = set()

    for rule_id in waiting:
        try:
            changed.add(_add_one(rule_id, now))
        except Exception:
            logger.exception("Recurring expense %s could not be added", rule_id)

            with SessionLocal() as db:
                db.query(Recurring).filter(Recurring.id == rule_id, Recurring.next_at <= now).update(
                    {"next_at": now + RETRY_AFTER}, synchronize_session=False,
                )
                db.commit()

    return sorted(changed - {None})
