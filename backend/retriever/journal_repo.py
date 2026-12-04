"""The user's journal: dated entries they write themselves.

Title and text are encrypted, so a text search reads the user's rows in the
date range and matches them here. The number of entries per user is capped,
which keeps that cheap. Every query filters by user_id.
"""

import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func

from common.sanitize import strip_hidden_characters
from database import SessionLocal
from models import JournalEntry

MAX_ENTRIES_PER_USER = 1000
MAX_TITLE_CHARS = 200
MAX_CONTENT_CHARS = 10_000
PREVIEW_CHARS = 160
# Lists this short carry each entry's full text, so opening one is instant
FULL_TEXT_LIMIT = 20
# An entry offered from a chat message is shorter than one written on the page
MAX_CHAT_ENTRY_CHARS = 2000
EARLIEST_DATE = date(1970, 1, 1)

_MARKERS = re.compile(r"\*\*|(?<!\w)\*|\*(?!\w)|^[ \t]*[-*][ \t]+", re.MULTILINE)


class EntryNotFound(Exception):
    """No such entry, or someone else's (the same answer)."""


class TooManyEntries(Exception):
    pass


class InvalidEntry(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _preview(content: str) -> str:
    return " ".join(_MARKERS.sub("", content).split())[:PREVIEW_CHARS]


def _entry(row: JournalEntry) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "content": row.content,
        "entry_date": row.entry_date,
        "updated_at": row.updated_at,
    }


def _checked(title: str, content: str, day: date) -> tuple[str, str]:
    title = " ".join(strip_hidden_characters(title or "").split())
    content = strip_hidden_characters(content or "").strip()

    if not title and not content:
        raise InvalidEntry("The entry is empty.")

    if len(title) > MAX_TITLE_CHARS or len(content) > MAX_CONTENT_CHARS:
        raise InvalidEntry("The entry is too long.")

    # A day ahead of UTC is still "today" east of it
    if not EARLIEST_DATE <= day <= _now().date() + timedelta(days=1):
        raise InvalidEntry("The date is not possible.")

    return title, content


def save_entry(user_id: str, entry_id: str, title: str, content: str, day: date) -> dict:
    """Add the entry, or change it when this user already has this id. The
    browser chooses the id, so repeating a save never makes a second entry."""

    title, content = _checked(title, content, day)

    with SessionLocal() as db:
        row = db.get(JournalEntry, entry_id)

        if row is None:
            count = db.query(func.count(JournalEntry.id)).filter(JournalEntry.user_id == user_id).scalar()

            if count >= MAX_ENTRIES_PER_USER:
                raise TooManyEntries()

            row = JournalEntry(id=entry_id, user_id=user_id, created_at=_now())
            db.add(row)

        elif row.user_id != user_id:
            raise EntryNotFound()

        # Changed on the page: the entry is the user's now, and stays when
        # the chat message it came from is forgotten or deleted
        if row.message_id:
            row.user_edited = True

        row.title = title
        row.content = content
        row.entry_date = day
        row.vector = None  # the text changed: embed it again
        row.updated_at = _now()
        saved = _entry(row)  # read before commit, or it is fetched again
        db.commit()
        return saved


def save_from_chat(
    user_id: str, entry_id: str, title: str, content: str, day: date,
    message_id: str, conversation_id: str,
) -> dict | None:
    """An entry the user approved in a chat. The id comes from the message,
    so the same approval can never make two entries. None when the journal
    is full or the entry is not valid (the facts still save)."""

    try:
        title, content = _checked(title, content, day)
    except InvalidEntry:
        return None

    with SessionLocal() as db:
        if db.get(JournalEntry, entry_id) is not None:
            return None

        count = db.query(func.count(JournalEntry.id)).filter(JournalEntry.user_id == user_id).scalar()

        if count >= MAX_ENTRIES_PER_USER:
            return None

        row = JournalEntry(
            id=entry_id, user_id=user_id, title=title, content=content, entry_date=day,
            message_id=message_id, conversation_id=conversation_id, user_edited=False,
            created_at=_now(), updated_at=_now(),
        )
        db.add(row)
        saved = _entry(row)
        db.commit()
        return saved


def drop_for_messages(db, message_ids: list[str]) -> int:
    """In the caller's session: delete the entries made from these chat
    messages, except those the user changed since. Entries written on the
    Journal page have no message and are never touched."""

    if not message_ids:
        return 0

    return (
        db.query(JournalEntry)
        .filter(JournalEntry.message_id.in_(message_ids), JournalEntry.user_edited.isnot(True))
        .delete(synchronize_session=False)
    )


def _owned(db, user_id: str, entry_id: str):
    return (
        db.query(JournalEntry)
        .filter(JournalEntry.user_id == user_id, JournalEntry.id == entry_id)
        .first()
    )


def get_entry(user_id: str, entry_id: str) -> dict:
    with SessionLocal() as db:
        row = _owned(db, user_id, entry_id)

        if row is None:
            raise EntryNotFound()

        return _entry(row)


def delete_entry(user_id: str, entry_id: str) -> bool:
    with SessionLocal() as db:
        row = _owned(db, user_id, entry_id)

        if row is None:
            return False

        db.delete(row)
        db.commit()
        return True


def _list_item(row: JournalEntry, limit: int) -> dict:
    item = {"id": row.id, "title": row.title, "entry_date": row.entry_date,
            "preview": _preview(row.content)}

    if limit <= FULL_TEXT_LIMIT:
        item["content"] = row.content

    return item


def items_by_ids(user_id: str, entry_ids: list[str], limit: int) -> list[dict]:
    """List items for these entries of this user, in the order given."""

    if not entry_ids:
        return []

    with SessionLocal() as db:
        rows = db.query(JournalEntry).filter(
            JournalEntry.user_id == user_id, JournalEntry.id.in_(entry_ids)
        )
        found = {row.id: _list_item(row, limit) for row in rows}

    return [found[entry_id] for entry_id in entry_ids if entry_id in found]


def without_vector(user_id: str, limit: int) -> list[dict]:
    with SessionLocal() as db:
        rows = (
            db.query(JournalEntry)
            .filter(JournalEntry.user_id == user_id, JournalEntry.vector.is_(None))
            .limit(limit)
            .all()
        )
        return [
            {"id": row.id, "text": f"{row.title}\n{row.content}".strip(), "updated_at": row.updated_at}
            for row in rows
        ]


def set_vector(user_id: str, entry_id: str, vector: str, updated_at) -> bool:
    """Only if the entry did not change while it was being embedded."""

    with SessionLocal() as db:
        row = _owned(db, user_id, entry_id)

        if row is None or row.updated_at != updated_at:
            return False

        row.vector = vector
        db.commit()
        return True


def vector_versions(user_id: str, date_from: date | None, date_to: date | None) -> list[tuple]:
    """(id, updated_at) of this user's embedded entries in the date range."""

    with SessionLocal() as db:
        mine = db.query(JournalEntry.id, JournalEntry.updated_at).filter(
            JournalEntry.user_id == user_id, JournalEntry.vector.isnot(None)
        )

        if date_from:
            mine = mine.filter(JournalEntry.entry_date >= date_from)
        if date_to:
            mine = mine.filter(JournalEntry.entry_date <= date_to)

        return [(row.id, row.updated_at) for row in mine.all()]


def read_vectors(user_id: str, entry_ids: list[str]) -> list[tuple[str, str]]:
    with SessionLocal() as db:
        rows = db.query(JournalEntry.id, JournalEntry.vector).filter(
            JournalEntry.user_id == user_id, JournalEntry.id.in_(entry_ids)
        )
        return [(row.id, row.vector) for row in rows.all() if row.vector]


def _count(query) -> int:
    # Counts ids only; an aggregate takes no ordering (Postgres refuses it)
    return query.order_by(None).with_entities(func.count(JournalEntry.id)).scalar()


def list_entries(
    user_id: str, query: str = "", date_from: date | None = None,
    date_to: date | None = None, limit: int = 5,
) -> dict:
    """{"items": previews, newest date first, "total": all of the user's
    entries, "matched": how many fit the search and dates}"""

    words = (query or "").casefold().split()

    with SessionLocal() as db:
        mine = db.query(JournalEntry).filter(JournalEntry.user_id == user_id)
        total = _count(mine)

        if date_from:
            mine = mine.filter(JournalEntry.entry_date >= date_from)
        if date_to:
            mine = mine.filter(JournalEntry.entry_date <= date_to)

        mine = mine.order_by(
            JournalEntry.entry_date.desc(), JournalEntry.created_at.desc(), JournalEntry.id
        )

        # Without a text search only the rows shown are read and decrypted
        if words:
            rows = []
            for row in mine.all():
                text = f"{row.title}\n{row.content}".casefold()
                if all(word in text for word in words):
                    rows.append(row)
            matched = len(rows)
            rows = rows[:limit]
        else:
            matched = _count(mine)
            rows = mine.limit(limit).all()

        items = [_list_item(row, limit) for row in rows]

    return {"items": items, "total": total, "matched": matched}
