"""The user's journal, through the records service (records_client).

The same functions this module has always had, so the chat code does not change;
every one of them is now one call to the records service. This service opens no
journal table. A refused or unreachable records service raises
records_client.RecordsError / RecordsUnavailable, except where the old function
answered "not saved" with False or None.
"""

import re
from datetime import date

import grpc

import records_client
import records_convert as convert
import records_pb2
from common.sanitize import strip_hidden_characters

# The same limits the records service enforces (a test keeps them equal), so a
# card can be checked before it is shown
MAX_ENTRIES_PER_USER = 1000
MAX_TITLE_CHARS = 200
MAX_CONTENT_CHARS = 10_000
PREVIEW_CHARS = 160
MAX_TAGS = 5
MAX_TAG_CHARS = 30
FULL_TEXT_LIMIT = 20
MAX_CHAT_ENTRY_CHARS = 2000
EARLIEST_DATE = date(1970, 1, 1)


class EntryNotFound(Exception):
    """No such entry, or someone else's (the same answer)."""


class TooManyEntries(Exception):
    pass


class InvalidEntry(ValueError):
    pass


def _call(method: str, request):
    """The reply; the service's refusals become the exceptions callers know."""

    try:
        return records_client.call(method, request)
    except records_client.RecordsError as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise EntryNotFound() from None

        if error.code == grpc.StatusCode.RESOURCE_EXHAUSTED:
            raise TooManyEntries() from None

        if error.code == grpc.StatusCode.INVALID_ARGUMENT:
            raise InvalidEntry(str(error)) from None

        raise


def clean_tags(tags) -> list[str]:
    """Lower case, one space between words, no leading #, no repeats."""

    clean: list[str] = []

    for tag in tags or []:
        tag = " ".join(strip_hidden_characters(str(tag)).split()).lstrip("#").strip().lower()

        if not tag:
            continue
        if len(tag) > MAX_TAG_CHARS:
            raise InvalidEntry("A tag is too long.")
        if tag not in clean:
            clean.append(tag)

    if len(clean) > MAX_TAGS:
        raise InvalidEntry("Too many tags.")

    return clean


def save_entry(
    user_id: str, entry_id: str, title: str, content: str, day: date, mood: int = 0, tags: list[str] | None = None,
    space_id: str = "",
) -> dict:
    """Add the entry (in `space_id`), or change it when this user already has this id (it keeps its space)."""

    clean_tags(tags)  # a bad tag is refused here with the same words as before

    return convert.journal_entry(_call("SaveJournal", records_pb2.SaveJournalRequest(
        user_id=user_id, id=entry_id, title=title or "", content=content or "", entry_date=convert.iso(day),
        mood=int(mood or 0), tags=list(tags or []), space_id=space_id,
    )))


def save_from_chat(
    user_id: str, entry_id: str, title: str, content: str, day: date, message_id: str, conversation_id: str,
) -> dict | None:
    """An entry the user approved in a chat. None when it already exists, the journal is full or it is not valid."""

    reply = records_client.call("SaveJournalFromChat", records_pb2.SaveJournalFromChatRequest(
        user_id=user_id, id=entry_id, title=title or "", content=content or "", entry_date=convert.iso(day),
        message_id=message_id or "", conversation_id=conversation_id or "",
    ))

    return convert.journal_entry(reply.entry) if reply.saved else None


def drop_for_messages(user_id: str, message_ids: list[str]) -> int:
    """Delete this user's entries made from these chat messages, except those the user changed since."""

    if not message_ids:
        return 0

    return records_client.call("DropJournalForMessages", records_pb2.DropJournalForMessagesRequest(
        user_id=user_id, message_ids=list(message_ids),
    )).dropped


def get_entry(user_id: str, entry_id: str) -> dict:
    return convert.journal_entry(_call("GetJournal", records_pb2.JournalIdRequest(user_id=user_id, id=entry_id)))


def days_with_entries(user_id: str, date_from: date, date_to: date) -> list[date]:
    reply = records_client.call("JournalEntryDays", records_pb2.JournalRangeRequest(
        user_id=user_id, date_from=convert.iso(date_from), date_to=convert.iso(date_to),
    ))

    return [convert.day(text) for text in reply.days]


def ids_between(user_id: str, date_from: date, date_to: date) -> list[dict]:
    reply = records_client.call("JournalIdsBetween", records_pb2.JournalRangeRequest(
        user_id=user_id, date_from=convert.iso(date_from), date_to=convert.iso(date_to),
    ))

    return [{"id": i.id, "date": convert.day(i.entry_date), "preview": i.preview} for i in reply.items]


def latest_for_change(user_id: str, conversation_id: str, day: date | None, wanted=None) -> dict | None:
    """The entry a chat means by "my journal entry": of the day given, else the
    newest one saved from this chat, else the newest. {"id", "title",
    "content", "date" (ISO)}. With `wanted`, only text it accepts counts."""

    reply = records_client.call("JournalChangeCandidates", records_pb2.JournalChangeCandidatesRequest(
        user_id=user_id, conversation_id=conversation_id or "", day=convert.iso(day),
    ))

    # The candidates come this chat's first, then the newest: the first one that fits is the answer
    chosen = next((c for c in reply.candidates if not wanted or wanted(c.content or "")), None)

    if chosen is None:
        return None

    return {"id": chosen.id, "title": chosen.title, "content": chosen.content, "date": chosen.entry_date}


def delete_entry(user_id: str, entry_id: str) -> bool:
    return records_client.call("DeleteJournal", records_pb2.JournalIdRequest(user_id=user_id, id=entry_id)).deleted


def items_by_ids(user_id: str, entry_ids: list[str], limit: int) -> list[dict]:
    """List items for these entries of this user, in the order given."""

    if not entry_ids:
        return []

    reply = records_client.call("JournalItemsByIds", records_pb2.JournalItemsByIdsRequest(
        user_id=user_id, ids=list(entry_ids), limit=limit,
    ))
    found = {entry.id: convert.journal_item(entry) for entry in reply.entries}

    return [found[entry_id] for entry_id in entry_ids if entry_id in found]


def without_vector(user_id: str, limit: int) -> list[dict]:
    reply = records_client.call("JournalWithoutVector", records_pb2.JournalWithoutVectorRequest(user_id=user_id, limit=limit))

    return [{"id": e.id, "text": e.text, "updated_at": convert.moment(e.updated_at)} for e in reply.entries]


def set_vector(user_id: str, entry_id: str, vector: str, updated_at) -> bool:
    """Only if the entry did not change while it was being embedded."""

    return records_client.call("SetJournalVector", records_pb2.SetJournalVectorRequest(
        user_id=user_id, id=entry_id, vector=vector, updated_at=convert.stamp(updated_at),
    )).stored


def vector_versions(user_id: str, date_from: date | None, date_to: date | None, space_id: str = "") -> list[tuple]:
    reply = records_client.call("JournalVectorVersions", records_pb2.JournalVectorVersionsRequest(
        user_id=user_id, date_from=convert.iso(date_from), date_to=convert.iso(date_to), space_id=space_id,
    ))

    return [(v.id, convert.moment(v.updated_at)) for v in reply.versions]


def read_vectors(user_id: str, entry_ids: list[str]) -> list[tuple[str, str]]:
    if not entry_ids:
        return []

    reply = records_client.call("ReadJournalVectors", records_pb2.ReadJournalVectorsRequest(user_id=user_id, ids=list(entry_ids)))

    return [(v.id, v.vector) for v in reply.vectors]


def list_entries(
    user_id: str, query: str = "", date_from: date | None = None, date_to: date | None = None,
    limit: int = 5, mood: int = 0, tag: str = "", space_id: str = "",
) -> dict:
    """{"items": previews, newest date first, "total": all of the user's entries (in the space, if given), "matched": how many fit}"""

    reply = records_client.call("ListJournal", records_pb2.ListJournalRequest(
        user_id=user_id, query=query or "", date_from=convert.iso(date_from), date_to=convert.iso(date_to),
        limit=limit, mood=mood or 0, tag=tag or "", space_id=space_id,
    ))

    return {"items": [convert.journal_item(e) for e in reply.entries], "total": reply.total, "matched": reply.matched}


def day_summaries(user_id: str, date_from: date, date_to: date, space_id: str = "") -> list[dict]:
    reply = records_client.call("JournalDays", records_pb2.JournalRangeRequest(
        user_id=user_id, date_from=convert.iso(date_from), date_to=convert.iso(date_to), space_id=space_id,
    ))

    return [{"entry_date": convert.day(d.entry_date), "count": d.count, "mood": round(d.mood, 2)} for d in reply.days]
