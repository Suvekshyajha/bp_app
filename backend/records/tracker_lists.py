"""The user's named lists ("Groceries", "Workouts") that hold their number records.

Every user has one default spending list, "Expenses", made the first time it is
needed; records saved before lists existed move into it. A list name is
encrypted at rest, so names are compared here, never in SQL. Every query
filters by user_id.
"""

import uuid
from datetime import datetime, timezone

import space_repo
from database import SessionLocal
from models import Recurring, TrackerList, TrackerRecord

from list_kinds import EXTRA

KINDS = ("spending", "workout") + EXTRA
DEFAULT_NAME = "Expenses"
MAX_LISTS_PER_USER = 30
MAX_NAME_CHARS = 40


def clean_name(text: str) -> str:
    """The name as stored: no leading #, one space between words."""

    return " ".join(str(text or "").lstrip("# \t").split())


def _key(name: str) -> str:
    return clean_name(name).casefold()


def _dict(row: TrackerList, count: int = 0) -> dict:
    return {
        "id": row.id, "name": row.name, "kind": row.kind, "is_default": bool(row.is_default), "count": count,
        "checklist": bool(row.checklist), "budget": row.budget or "", "budget_unit": row.budget_unit or "",
        "space_id": row.space_id or "",
    }


def _mine(db, user_id: str):
    return db.query(TrackerList).filter(TrackerList.user_id == user_id)


def _ensure_default(db, user_id: str) -> TrackerList:
    """The user's default list, made now if it does not exist, with every record
    saved before lists existed moved into it."""

    row = _mine(db, user_id).filter(TrackerList.is_default.is_(True)).first()

    if row is None:
        taken = _mine(db, user_id).all()
        name, number = DEFAULT_NAME, 1

        while _taken(taken, name):
            number += 1
            name = f"{DEFAULT_NAME} {number}"

        row = TrackerList(
            id=str(uuid.uuid4()), user_id=user_id, name=name, kind="spending", is_default=True,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.flush()

    db.query(TrackerRecord).filter(
        TrackerRecord.user_id == user_id, TrackerRecord.list_id.is_(None)
    ).update({TrackerRecord.list_id: row.id}, synchronize_session=False)
    db.commit()

    return row


def default_id(db, user_id: str) -> str:
    return _ensure_default(db, user_id).id


def owns(db, user_id: str, list_id: str) -> bool:
    return _mine(db, user_id).filter(TrackerList.id == list_id).first() is not None


def default_list(user_id: str) -> dict:
    with SessionLocal() as db:
        return _dict(_ensure_default(db, user_id))


def all_lists(user_id: str) -> list[dict]:
    """The user's lists, the default first and the rest oldest first, each with its record count."""

    with SessionLocal() as db:
        _ensure_default(db, user_id)
        rows = _mine(db, user_id).order_by(TrackerList.is_default.desc(), TrackerList.created_at).all()
        counts: dict[str, int] = {}

        for (list_id,) in db.query(TrackerRecord.list_id).filter(TrackerRecord.user_id == user_id).all():
            counts[list_id] = counts.get(list_id, 0) + 1

        return [_dict(row, counts.get(row.id, 0)) for row in rows]


def existing(user_id: str) -> list[dict]:
    """The lists the user already has. Only reads, unlike all_lists."""

    with SessionLocal() as db:
        return [_dict(row) for row in _mine(db, user_id).order_by(TrackerList.created_at).all()]


def get_list(user_id: str, list_id: str) -> dict | None:
    with SessionLocal() as db:
        row = _mine(db, user_id).filter(TrackerList.id == list_id).first()

        return _dict(row) if row else None


def _taken(rows, name: str, except_id: str | None = None) -> bool:
    return any(_key(row.name) == _key(name) and row.id != except_id for row in rows)


def create_list(user_id: str, name: str, kind: str, checklist: bool = False, space_id: str = "") -> dict | None:
    """A new list (a checklist only if it is a spending list), or None when the name or kind is not valid, the name is
    already used (ignoring case), or the user is at the cap. Raises SpaceNotFound."""

    name = clean_name(name)

    if not name or len(name) > MAX_NAME_CHARS or kind not in KINDS:
        return None

    with SessionLocal() as db:
        _ensure_default(db, user_id)
        space = space_repo.checked(db, user_id, space_id)
        rows = _mine(db, user_id).all()

        if len(rows) >= MAX_LISTS_PER_USER or _taken(rows, name):
            return None

        row = TrackerList(
            id=str(uuid.uuid4()), user_id=user_id, name=name, kind=kind, is_default=False,
            checklist=bool(checklist) and kind == "spending", created_at=datetime.now(timezone.utc),
            space_id=space,
        )
        db.add(row)
        db.commit()

        return _dict(row)


def rename_list(user_id: str, list_id: str, name: str) -> dict | None:
    name = clean_name(name)

    if not name or len(name) > MAX_NAME_CHARS:
        return None

    with SessionLocal() as db:
        rows = _mine(db, user_id).all()
        row = next((item for item in rows if item.id == list_id), None)

        if row is None or _taken(rows, name, except_id=list_id):
            return None

        row.name = name
        db.commit()

        return _dict(row)


def write_budget(user_id: str, list_id: str, amount: str | None, unit: str) -> dict | None:
    """Store (or, with amount None, remove) a spending list's budget. None when
    the list is not theirs or is not a spending list. Checking the amount is
    tracker_budget's job."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(TrackerList.id == list_id).first()

        if row is None or row.kind != "spending":
            return None

        row.budget = amount
        row.budget_unit = unit if amount is not None else None
        db.commit()

        return _dict(row)


def delete_list(user_id: str, list_id: str) -> bool:
    """Delete a list and its records. When it was the default, another spending
    list takes its place (a plain one first), so chat records still have a home;
    with none left, a new empty one is made when it is next needed."""

    with SessionLocal() as db:
        _ensure_default(db, user_id)
        row = _mine(db, user_id).filter(TrackerList.id == list_id).first()

        if row is None:
            return False

        db.query(TrackerRecord).filter(
            TrackerRecord.user_id == user_id, TrackerRecord.list_id == list_id
        ).delete(synchronize_session=False)
        # What was to be added to it has no home any more
        db.query(Recurring).filter(
            Recurring.user_id == user_id, Recurring.list_id == list_id
        ).delete(synchronize_session=False)
        was_default = row.is_default
        db.delete(row)
        db.flush()

        if was_default:
            heir = (
                _mine(db, user_id).filter(TrackerList.kind == "spending")
                .order_by(TrackerList.checklist, TrackerList.created_at).first()
            )

            if heir is not None:
                heir.is_default = True

        db.commit()

        return True


def kind_of(db, user_id: str, list_id: str) -> str | None:
    """The kind of one of the user's lists, or None when it is not theirs."""

    row = _mine(db, user_id).filter(TrackerList.id == list_id).first()

    return row.kind if row else None


def clear_list(user_id: str, list_id: str) -> bool:
    """Delete every record of a list and keep the list. False when it is not theirs."""

    with SessionLocal() as db:
        _ensure_default(db, user_id)

        if not owns(db, user_id, list_id):
            return False

        db.query(TrackerRecord).filter(
            TrackerRecord.user_id == user_id, TrackerRecord.list_id == list_id
        ).delete(synchronize_session=False)
        db.commit()

        return True
