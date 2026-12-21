"""Number records (amount, unit, category, day), through the records service.

The same functions this module has always had; each is now one call to the
records service, which owns the data, adds up the totals and checks every value
again. This service opens no records table. A save the service refuses (the
list is not the user's, the user is at the cap, a value is not valid) answers
False, as before; an unreachable service raises records_client.RecordsUnavailable.
"""

from datetime import date
from decimal import Decimal

import grpc

import records_client
import records_convert as convert
import records_pb2

MAX_RECORDS_PER_USER = 5000


def _is_no(error: records_client.RecordsError) -> bool:
    return error.code in (
        grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT, grpc.StatusCode.RESOURCE_EXHAUSTED,
        grpc.StatusCode.FAILED_PRECONDITION, grpc.StatusCode.ALREADY_EXISTS,  # the record does not fit its list's kind / a habit repeat
    )


class RecordRefused(Exception):
    """The records service said no with a reason the user can read (a record that does not fit its list, or a habit
    already logged that day). Only raised when the caller asks to explain; otherwise save_record just returns False."""

    def __init__(self, code: grpc.StatusCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def save_record(
    user_id: str, record_id: str, amount: Decimal, unit: str, category: str, day: date,
    message_id: str, conversation_id: str, *, replace: bool = False, list_id: str | None = None,
    detail: dict | None = None, explain: bool = False,
) -> bool:
    """Save a new record. False when the id already exists (nothing changes),
    or the user is at the cap. With replace, a record the user already has
    under this id is edited instead (the Tracker page). A list_id must be one
    of the user's own lists, or nothing is saved. With explain, a record that does not fit its list or a habit
    already logged raises RecordRefused (with the reason) instead of returning False."""

    try:
        return records_client.call("SaveRecord", records_pb2.SaveRecordRequest(
            user_id=user_id, id=record_id, amount=str(amount), unit=unit or "", category=category, entry_date=convert.iso(day),
            message_id=message_id or "", conversation_id=conversation_id or "", replace=replace, list_id=list_id or "",
            detail=convert.detail_message(detail), has_detail=bool(detail),
        )).saved
    except records_client.RecordsError as error:
        if explain and error.code in (grpc.StatusCode.FAILED_PRECONDITION, grpc.StatusCode.ALREADY_EXISTS):
            raise RecordRefused(error.code, str(error)) from None

        if _is_no(error):
            return False

        raise


def update_record(
    user_id: str, record_id: str, *, amount: Decimal | None = None, unit: str | None = None,
    category: str | None = None, day: date | None = None, detail: dict | None = None,
) -> dict | None:
    """Change only the given fields of one of the user's records."""

    try:
        reply = records_client.call("UpdateRecord", records_pb2.UpdateRecordRequest(
            user_id=user_id, id=record_id,
            has_amount=amount is not None, amount=str(amount) if amount is not None else "",
            has_unit=unit is not None, unit=unit or "",
            has_category=category is not None, category=category or "",
            has_day=day is not None, entry_date=convert.iso(day),
            has_detail=detail is not None, detail=convert.detail_message(detail),
        ))
    except records_client.RecordsError as error:
        if _is_no(error):
            return None

        raise

    return convert.record(reply.record)


def _one(method: str, request) -> dict | None:
    reply = records_client.call(method, request)

    return convert.record(reply.record) if reply.found else None


def get_record(user_id: str, record_id: str) -> dict | None:
    """One of the user's records, or None when it is not theirs."""

    return _one("GetRecord", records_pb2.RecordIdRequest(user_id=user_id, id=record_id))


def set_done(user_id: str, record_id: str, done: bool) -> dict | None:
    """Tick a record off (or back on) the user's list. None when it is not theirs."""

    try:
        reply = records_client.call("SetRecordDone", records_pb2.SetRecordDoneRequest(
            user_id=user_id, id=record_id, done=bool(done),
        ))
    except records_client.RecordsError as error:
        if _is_no(error):
            return None

        raise

    return convert.record(reply.record)


def latest_in_conversation(user_id: str, conversation_id: str) -> dict | None:
    """The record most recently approved in this chat, for "sorry, it was 350"."""

    return _one("LatestRecordInChat", records_pb2.LatestRecordInChatRequest(user_id=user_id, conversation_id=conversation_id or ""))


def find_repeat(
    user_id: str, conversation_id: str, amount: Decimal, unit: str, category: str, day: date, within_minutes: int = 10,
) -> dict | None:
    """A record with the same values saved from this chat a moment ago."""

    return _one("FindRepeatRecord", records_pb2.FindRepeatRecordRequest(
        user_id=user_id, conversation_id=conversation_id or "", amount=str(amount), unit=unit or "", category=category,
        entry_date=convert.iso(day), within_minutes=within_minutes,
    ))


def totals(
    user_id: str, date_from: date, date_to: date, category: str | None = None, *, list_id: str | None = None,
) -> list[dict]:
    """Per category and unit: how much and how many, added up by the records service, never by a model."""

    reply = records_client.call("RecordTotals", records_pb2.RecordTotalsRequest(
        user_id=user_id, date_from=convert.iso(date_from), date_to=convert.iso(date_to),
        category=category or "", list_id=list_id or "",
    ))

    return [
        {"category": t.category, "unit": t.unit, "total": Decimal(t.total), "count": t.count} for t in reply.totals
    ]


def list_records(
    user_id: str, date_from: date | None, date_to: date | None, category: str | None, limit: int,
    *, list_id: str | None = None,
) -> dict:
    """The newest records first: {"items", "total" (all of the user's), "matched"}."""

    reply = records_client.call("ListRecords", records_pb2.ListRecordsRequest(
        user_id=user_id, date_from=convert.iso(date_from), date_to=convert.iso(date_to), category=category or "",
        limit=max(limit, 0), list_id=list_id or "",
    ))

    return {"items": [convert.record(item) for item in reply.items], "total": reply.total, "matched": reply.matched}


def delete_record(user_id: str, record_id: str) -> bool:
    return records_client.call("DeleteRecord", records_pb2.RecordIdRequest(user_id=user_id, id=record_id)).deleted


def units(user_id: str) -> list[str]:
    """The units the user has used, for suggestions."""

    return list(records_client.call("RecordUnits", records_pb2.UserRequest(user_id=user_id)).values)


def categories(user_id: str) -> list[str]:
    return list(records_client.call("RecordCategories", records_pb2.UserRequest(user_id=user_id)).values)
