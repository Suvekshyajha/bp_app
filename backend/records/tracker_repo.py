"""Number records (amount, unit, category, day): saving, finding, totals.

Amount, unit and category are encrypted at rest, so SQL cannot add them up:
the user's own rows are read and totalled here, in Decimal. The number of
records per user is capped, which keeps that cheap. Every query filters by
user_id.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.exc import IntegrityError

from database import SessionLocal
import tracker_lists
from common import workout_detail as tracker_workout
from models import TrackerRecord

MAX_RECORDS_PER_USER = 5000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _record(row: TrackerRecord) -> dict:
    return {
        "id": row.id,
        "amount": Decimal(row.amount),
        "unit": row.unit or "",
        "category": row.category,
        "date": row.entry_date,
        "list_id": row.list_id,
        "done": bool(row.done),
        "detail": tracker_workout.loads(row.detail),
    }


def _mine(
    db, user_id: str, date_from: date | None = None, date_to: date | None = None, list_id: str | None = None,
):
    query = db.query(TrackerRecord).filter(TrackerRecord.user_id == user_id)

    if list_id:
        query = query.filter(TrackerRecord.list_id == list_id)

    if date_from:
        query = query.filter(TrackerRecord.entry_date >= date_from)

    if date_to:
        query = query.filter(TrackerRecord.entry_date <= date_to)

    return query


def save_record(
    user_id: str, record_id: str, amount: Decimal, unit: str, category: str, day: date,
    message_id: str, conversation_id: str, *, replace: bool = False, list_id: str | None = None,
    detail: dict | None = None,
) -> bool:
    """Save a new record. False when the id already exists (nothing changes),
    or the user is at the cap. With replace, a record the user already has
    under this id is edited instead (the Tracker page). A list_id
    must be one of the user's own lists, or nothing is saved."""

    with SessionLocal() as db:
        if list_id and not tracker_lists.owns(db, user_id, list_id):
            return False

        row = db.get(TrackerRecord, record_id)

        if row is not None:
            if not replace or row.user_id != user_id:
                return False

            row.amount, row.unit, row.category, row.entry_date = str(amount), unit, category, day

            if list_id:
                row.list_id = list_id

            row.detail = tracker_workout.dumps(detail)

            row.updated_at = _now()
            db.commit()
            return True

        if _mine(db, user_id).count() >= MAX_RECORDS_PER_USER:
            return False

        db.add(TrackerRecord(
            id=record_id, user_id=user_id, entry_date=day, amount=str(amount), unit=unit,
            category=category, message_id=message_id or None, conversation_id=conversation_id or None,
            list_id=list_id or tracker_lists.default_id(db, user_id), detail=tracker_workout.dumps(detail),
            created_at=_now(), updated_at=_now(),
        ))

        try:
            db.commit()
        except IntegrityError:  # the same id saved at the same moment
            db.rollback()
            return False

    return True


def update_record(
    user_id: str, record_id: str, *, amount: Decimal | None = None, unit: str | None = None,
    category: str | None = None, day: date | None = None, detail: dict | None = None,
) -> dict | None:
    """Change only the given fields of one of the user's records."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(TrackerRecord.id == record_id).first()

        if row is None:
            return None

        if amount is not None:
            row.amount = str(amount)

        if unit is not None:
            row.unit = unit

        if category is not None:
            row.category = category

        if day is not None:
            row.entry_date = day

        if detail is not None:
            row.detail = tracker_workout.dumps(detail)

        row.updated_at = _now()
        db.commit()

        return _record(row)


def get_record(user_id: str, record_id: str) -> dict | None:
    """One of the user's records, or None when it is not theirs."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(TrackerRecord.id == record_id).first()

        return _record(row) if row else None


def set_done(user_id: str, record_id: str, done: bool) -> dict | None:
    """Tick a record off (or back on) the user's list. None when it is not theirs."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(TrackerRecord.id == record_id).first()

        if row is None:
            return None

        row.done = bool(done)
        row.updated_at = _now()
        db.commit()

        return _record(row)


def latest_in_conversation(user_id: str, conversation_id: str) -> dict | None:
    """The record most recently approved in this chat, for "sorry, it was 350"."""

    with SessionLocal() as db:
        row = (
            _mine(db, user_id)
            .filter(TrackerRecord.conversation_id == conversation_id)
            .order_by(TrackerRecord.created_at.desc())
            .first()
        )

        return _record(row) if row else None


def find_repeat(
    user_id: str, conversation_id: str, amount: Decimal, unit: str, category: str, day: date,
    within_minutes: int = 10,
) -> dict | None:
    """A record with the same values saved from this chat a moment ago."""

    since = _now() - timedelta(minutes=within_minutes)

    with SessionLocal() as db:
        rows = (
            _mine(db, user_id, day, day)
            .filter(TrackerRecord.conversation_id == conversation_id, TrackerRecord.created_at >= since)
            .all()
        )

        for row in rows:
            found = _record(row)

            if (found["amount"], found["unit"], found["category"]) == (amount, unit, category):
                return found

    return None


def totals(
    user_id: str, date_from: date, date_to: date, category: str | None = None, *, list_id: str | None = None,
) -> list[dict]:
    """Per category and unit: how much and how many, added up here, never by a model."""

    sums: dict[tuple[str, str], dict] = {}

    with SessionLocal() as db:
        for row in _mine(db, user_id, date_from, date_to, list_id).all():
            found = _record(row)

            if category and found["category"] != category:
                continue

            key = (found["category"], found["unit"])
            line = sums.setdefault(key, {"category": key[0], "unit": key[1], "total": Decimal(0), "count": 0})
            line["total"] += found["amount"]
            line["count"] += 1

    return [sums[key] for key in sorted(sums)]


def list_records(
    user_id: str, date_from: date | None, date_to: date | None, category: str | None, limit: int,
    *, list_id: str | None = None,
) -> dict:
    """The newest records first: {"items", "total" (all of the user's), "matched"}."""

    with SessionLocal() as db:
        total = _mine(db, user_id).count()
        rows = (
            _mine(db, user_id, date_from, date_to, list_id)
            .order_by(TrackerRecord.entry_date.desc(), TrackerRecord.created_at.desc())
            .all()
        )

    found = [_record(row) for row in rows]

    if category:
        found = [record for record in found if record["category"] == category]

    return {"items": found[: max(limit, 0)], "total": total, "matched": len(found)}


def delete_record(user_id: str, record_id: str) -> bool:
    with SessionLocal() as db:
        gone = _mine(db, user_id).filter(TrackerRecord.id == record_id).delete()
        db.commit()

    return gone > 0


def units(user_id: str) -> list[str]:
    """The units the user has used, for suggestions."""

    with SessionLocal() as db:
        return sorted({row.unit for row in _mine(db, user_id).all() if row.unit})


def categories(user_id: str) -> list[str]:
    with SessionLocal() as db:
        return sorted({row.category for row in _mine(db, user_id).all()})
