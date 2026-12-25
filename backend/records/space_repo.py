"""The user's spaces: names ("Semester exams") that lists, journal entries, documents and chats can be grouped under.

A space owns nothing. Whatever belongs to one carries its id as a tag beside its own user_id, and every
query filters by both, so another user's space id matches nothing. A name is encrypted at rest, so names
are compared here, never in SQL. Nothing here logs a name.
"""

from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

import validation
from database import SessionLocal
from models import JournalEntry, Space, TrackerList

MAX_SPACES_PER_USER = 20

TAGGED = (TrackerList, JournalEntry)  # what this service keeps that can belong to a space


class InvalidName(Exception):
    """Empty after cleaning, or too long."""


class NameTaken(Exception):
    """The user already has a space of this name (ignoring case)."""


class TooManySpaces(Exception):
    pass


class SpaceNotFound(Exception):
    """No such space, or someone else's (the same answer)."""


def _dict(row: Space) -> dict:
    return {"id": row.id, "name": row.name, "created_at": row.created_at}


def _mine(db, user_id: str):
    return db.query(Space).filter(Space.user_id == user_id)


def _checked(name: str) -> str:
    clean = validation.space_name(name)

    if clean is None:
        raise InvalidName

    return clean


def _refuse_taken(rows: list[Space], name: str, except_id: str | None = None) -> None:
    if any(row.name.casefold() == name.casefold() and row.id != except_id for row in rows):
        raise NameTaken


def create(user_id: str, space_id: str, name: str) -> dict:
    """A new space. Raises InvalidName, NameTaken or TooManySpaces."""

    name = _checked(name)

    with SessionLocal() as db:
        rows = _mine(db, user_id).all()
        _refuse_taken(rows, name)

        if len(rows) >= MAX_SPACES_PER_USER:
            raise TooManySpaces

        row = Space(id=space_id, user_id=user_id, name=name, created_at=datetime.now(timezone.utc))
        db.add(row)

        try:
            db.commit()
        except IntegrityError:  # the id is in use, perhaps by someone else: whatever is there stays
            db.rollback()
            raise NameTaken from None

        return _dict(row)


def list_all(user_id: str) -> list[dict]:
    """The user's spaces, the oldest first."""

    with SessionLocal() as db:
        return [_dict(row) for row in _mine(db, user_id).order_by(Space.created_at, Space.id).all()]


def get(user_id: str, space_id: str) -> dict | None:
    with SessionLocal() as db:
        row = _mine(db, user_id).filter(Space.id == space_id).first()

        return _dict(row) if row else None


def checked(db, user_id: str, space_id: str) -> str | None:
    """The tag to store for this space (None for ""). Raises SpaceNotFound."""

    if not space_id:
        return None

    if _mine(db, user_id).filter(Space.id == space_id).first() is None:
        raise SpaceNotFound

    return space_id


def move(model, user_id: str, item_id: str, space_id: str) -> bool:
    """Put one of the user's lists or entries (one of TAGGED) in a space, or in none with "". False when the
    item is not theirs. Raises SpaceNotFound. Nothing else about the item changes."""

    with SessionLocal() as db:
        row = db.query(model).filter(model.user_id == user_id, model.id == item_id).first()

        if row is None:
            return False

        row.space_id = checked(db, user_id, space_id)
        db.commit()

        return True


def rename(user_id: str, space_id: str, name: str) -> dict | None:
    """None when the space is not theirs. Raises InvalidName or NameTaken."""

    name = _checked(name)

    with SessionLocal() as db:
        rows = _mine(db, user_id).all()
        row = next((item for item in rows if item.id == space_id), None)

        if row is None:
            return None

        _refuse_taken(rows, name, except_id=space_id)
        row.name = name
        db.commit()

        return _dict(row)


def delete(user_id: str, space_id: str) -> bool:
    """Delete a space and clear its tag, together. The lists and entries in it stay. False when it is not theirs."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(Space.id == space_id).first()

        if row is None:
            return False

        for model in TAGGED:
            db.query(model).filter(model.user_id == user_id, model.space_id == space_id).update(
                {model.space_id: None}, synchronize_session=False,
            )

        db.delete(row)
        db.commit()

        return True
