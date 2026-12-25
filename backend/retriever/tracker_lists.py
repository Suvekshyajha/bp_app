"""The user's named lists ("Groceries", "Workouts") that hold their number records,
through the records service.

Every user has one default spending list, "Expenses", made the first time it is
needed. The records service stores and checks the lists; finding which list a
message names ("add milk 60 to groceries") is reading the user's words, so it
stays here, over the lists the service returns.
"""

import re
from difflib import SequenceMatcher

import grpc

import records_client
import records_convert as convert
import records_pb2

KINDS = ("spending", "workout", "habit", "total", "average", "reading")
DEFAULT_NAME = "Expenses"
MAX_LISTS_PER_USER = 30
MAX_NAME_CHARS = 40


def clean_name(text: str) -> str:
    """The name as stored: no leading #, one space between words."""

    return " ".join(str(text or "").lstrip("# \t").split())


def _key(name: str) -> str:
    return clean_name(name).casefold()


def _lists(method: str, user_id: str) -> list[dict]:
    reply = records_client.call(method, records_pb2.UserRequest(user_id=user_id))

    return [convert.tracker_list(item) for item in reply.lists]


def _one(reply) -> dict | None:
    return convert.tracker_list(reply.list) if reply.found else None


_NO = (grpc.StatusCode.INVALID_ARGUMENT, grpc.StatusCode.ALREADY_EXISTS, grpc.StatusCode.RESOURCE_EXHAUSTED, grpc.StatusCode.NOT_FOUND)


class KindsOff(Exception):
    """The records service has the extra list kinds switched off: nothing was made."""


class SpaceNotFound(Exception):
    """The space the list should be made in is not one of the user's: nothing was made."""


def _answered(method: str, request):
    """The reply, or None when the service says no (a bad or used name, the cap, not the user's)."""

    try:
        return records_client.call(method, request)
    except records_client.RecordsError as error:
        if error.code in _NO:
            return None

        raise


def default_list(user_id: str) -> dict:
    return convert.tracker_list(records_client.call("DefaultTrackerList", records_pb2.UserRequest(user_id=user_id)))


def all_lists(user_id: str, space_id: str = "") -> list[dict]:
    """The user's lists (or those of one space), the default first and the rest oldest first, each with its record count."""

    return [item for item in _lists("ListTrackerLists", user_id) if not space_id or item["space_id"] == space_id]


def existing(user_id: str) -> list[dict]:
    """The lists the user already has. Only reads, unlike all_lists."""

    return _lists("ExistingTrackerLists", user_id)


def get_list(user_id: str, list_id: str) -> dict | None:
    return _one(records_client.call("GetTrackerList", records_pb2.TrackerListIdRequest(user_id=user_id, list_id=list_id)))


def create_list(user_id: str, name: str, kind: str, checklist: bool = False, space_id: str = "") -> dict | None:
    """A new list (a checklist only if it is a spending list), or None when the name or kind is not valid, the name is
    already used (ignoring case), or the user is at the cap. Raises SpaceNotFound."""

    try:
        reply = records_client.call("CreateTrackerList", records_pb2.CreateTrackerListRequest(
            user_id=user_id, name=name or "", kind=kind or "", checklist=bool(checklist), space_id=space_id,
        ))
    except records_client.RecordsError as error:
        if error.code == grpc.StatusCode.FAILED_PRECONDITION:
            raise KindsOff from None

        if error.code == grpc.StatusCode.NOT_FOUND:
            raise SpaceNotFound from None

        if error.code in _NO:
            return None

        raise

    return _one(reply)


def rename_list(user_id: str, list_id: str, name: str) -> dict | None:
    reply = _answered("RenameTrackerList", records_pb2.RenameTrackerListRequest(
        user_id=user_id, list_id=list_id, name=name or "",
    ))

    return _one(reply) if reply else None


def write_budget(user_id: str, list_id: str, amount: str | None, unit: str) -> dict | None:
    """Store (or, with amount None, remove) a spending list's budget. None when
    the list is not theirs or is not a spending list."""

    if amount is None:
        gone = records_client.call("ClearBudget", records_pb2.TrackerListIdRequest(user_id=user_id, list_id=list_id)).deleted

        return get_list(user_id, list_id) if gone else None

    return _one(records_client.call("SetBudget", records_pb2.SetBudgetRequest(
        user_id=user_id, list_id=list_id, amount=amount, unit=unit or "",
    )))


def delete_list(user_id: str, list_id: str) -> bool:
    """Delete a list and its records. When it was the default, another spending list takes its place."""

    reply = _answered("DeleteTrackerList", records_pb2.TrackerListIdRequest(user_id=user_id, list_id=list_id))

    return bool(reply and reply.deleted)


def clear_list(user_id: str, list_id: str) -> bool:
    """Delete every record of a list and keep the list. False when it is not theirs."""

    reply = _answered("ClearTrackerList", records_pb2.TrackerListIdRequest(user_id=user_id, list_id=list_id))

    return bool(reply and reply.deleted)


def measure_names(user_id: str) -> list[str]:
    """The names of the user's lists that add up or average a measure (water, sleep). Only reads."""

    return [item["name"] for item in existing(user_id) if item["kind"] in ("total", "average")]


def workout_names(user_id: str) -> list[str]:
    """The names of the user's workout lists. Only reads: it never makes the
    default list, so it is safe to ask for every chat message."""

    return [item["name"] for item in existing(user_id) if item["kind"] == "workout"]


_ASKED_FOR = re.compile(r"(?<!\w)(?:add|put|save|log)\b.*?\b(?:in|to|on|into|under)\s+(?:the\s+|my\s+)?([a-z]{3,40})")


def _nearly_named(words: str, rows: list[dict]) -> dict | None:
    """The one list whose name is close to the word after "add ... in"."""

    found = _ASKED_FOR.search(words)

    if not found:
        return None

    said = found[1].rstrip("s")
    close = [row for row in rows if SequenceMatcher(None, said, _key(row["name"]).rstrip("s")).ratio() >= 0.8]

    return close[0] if len(close) == 1 else None


def find_all_in_text(user_id: str, message: str) -> list[dict]:
    """Every list a message names, whole names in the user's own words, in the order they are
    said ("total groceries and lunch"). A longer name hides a shorter one inside it, so "Food
    court" is not also "Food". Reads only: it never creates the default list."""

    words = " ".join(str(message or "").casefold().split())
    found: list[tuple[int, dict]] = []

    for row in sorted(existing(user_id), key=lambda item: -len(_key(item["name"]))):
        pattern = r"(?<!\w)" + re.escape(_key(row["name"])) + r"(?!\w)"
        hit = re.search(pattern, words)

        if hit:
            found.append((hit.start(), row))
            words = re.sub(pattern, lambda m: " " * len(m.group(0)), words)

    return [entry for _, entry in sorted(found, key=lambda item: item[0])]


def find_in_text(user_id: str, message: str) -> dict | None:
    """The list a message names ("add milk 60 to groceries"): a whole list name
    in the user's own words, the longest if several. After "add in ..." a
    singular, plural or slightly misspelt name counts too. Else None."""

    words = " ".join(str(message or "").casefold().split())
    best: dict | None = None
    rows = all_lists(user_id)  # makes the default list, as this function always did

    for row in rows:
        name = _key(row["name"])

        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", words) and (best is None or len(name) > len(_key(best["name"]))):
            best = row

    return best or _nearly_named(words, rows)
