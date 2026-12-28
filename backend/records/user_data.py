"""Everything this service keeps about one user: for the download of their data, and to erase it with the account.

The tables come from the models themselves, so a table added later is in both without a change here.
Nothing here logs a row.
"""

import json
from datetime import date, datetime

import models  # noqa: F401  (registers the tables)
from database import Base, SessionLocal

PAGE_BYTES = 1_000_000  # a gRPC message holds 4 MB
MAX_ROWS = 200

# Not the user's words: whose row it is (they know), and numbers worked out from the text for the search
LEFT_OUT = {"user_id", "vector"}


def tables() -> dict:
    """Table name to model, for every table that belongs to a user."""

    return {
        mapper.local_table.name: mapper.class_ for mapper in Base.registry.mappers if "user_id" in mapper.columns
    }


def _plain(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def rows(user_id: str, table: str, after: str, limit: int) -> tuple[list[str], str]:
    """One page of the user's rows as JSON texts, in the order of their ids, and the id to go on after
    ("" = that was all). Raises KeyError for a table that is not one of ours."""

    model = tables()[table]
    names = [column.key for column in model.__mapper__.columns if column.key not in LEFT_OUT]
    limit = min(limit, MAX_ROWS) if limit > 0 else MAX_ROWS

    with SessionLocal() as db:
        found = (
            db.query(model).filter(model.user_id == user_id, model.id > after)
            .order_by(model.id).limit(limit + 1).all()
        )
        page, size = [], 0

        for row in found[:limit]:
            text = json.dumps({name: _plain(getattr(row, name)) for name in names}, ensure_ascii=False)
            size += len(text.encode())

            if page and size > PAGE_BYTES:
                break

            page.append(text)

        return page, found[len(page) - 1].id if len(page) < len(found) else ""


def erase(user_id: str) -> int:
    """Delete every row of the user, for good, in one transaction. Returns how many there were."""

    with SessionLocal() as db:
        gone = sum(
            db.query(model).filter(model.user_id == user_id).delete(synchronize_session=False)
            for model in tables().values()
        )
        db.commit()

        return gone
