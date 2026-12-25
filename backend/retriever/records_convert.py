"""Records service messages <-> the dicts the chat code has always used."""

from datetime import date, datetime
from decimal import Decimal

import records_pb2


def day(text: str) -> date | None:
    return date.fromisoformat(text) if text else None


def iso(value: date | None) -> str:
    return value.isoformat() if value else ""


def moment(stamp) -> datetime:
    """UTC without a label: how the database has always handed times out."""

    return stamp.ToDatetime()


def stamp(value: datetime):
    from google.protobuf.timestamp_pb2 import Timestamp

    found = Timestamp()
    found.FromDatetime(value)

    return found


def detail_dict(message) -> dict:
    """The fields that were given (0 and empty mean "not given"), in the usual order."""

    found = {
        "sets": message.sets, "reps": message.reps, "weight": message.weight,
        "weight_unit": message.weight_unit, "minutes": message.minutes,
    }

    return {key: value for key, value in found.items() if value}


def detail_message(detail: dict | None) -> records_pb2.WorkoutDetail:
    detail = detail or {}

    return records_pb2.WorkoutDetail(
        sets=int(detail.get("sets") or 0), reps=int(detail.get("reps") or 0), weight=str(detail.get("weight") or ""),
        weight_unit=str(detail.get("weight_unit") or ""), minutes=int(detail.get("minutes") or 0),
    )


def record(message) -> dict:
    return {
        "id": message.id, "amount": Decimal(message.amount), "unit": message.unit, "category": message.category,
        "date": day(message.entry_date), "list_id": message.list_id or None, "done": message.done,
        "detail": detail_dict(message.detail),
    }


def tracker_list(message) -> dict:
    return {
        "id": message.id, "name": message.name, "kind": message.kind, "is_default": message.is_default,
        "count": message.count, "checklist": message.checklist, "budget": message.budget,
        "budget_unit": message.budget_unit, "space_id": message.space_id,
    }


def journal_item(message) -> dict:
    """A list item (preview, no text unless it carries it)."""

    item = {
        "id": message.id, "title": message.title, "entry_date": day(message.entry_date), "preview": message.preview,
        "mood": message.mood, "tags": list(message.tags), "space_id": message.space_id,
    }

    if message.has_content:
        item["content"] = message.content

    return item


def journal_entry(message) -> dict:
    """A whole entry, as save_entry and get_entry always returned it."""

    return {
        "id": message.id, "title": message.title, "content": message.content, "entry_date": day(message.entry_date),
        "updated_at": moment(message.updated_at), "mood": message.mood, "tags": list(message.tags),
        "space_id": message.space_id,
    }
