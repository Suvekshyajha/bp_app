"""Renaming a Tracker list from chat, by code: no model call.

"rename my groceries list to Shopping" changes the name at once. A rename can
be undone by renaming back, so it asks nothing first (ticking works the same).
Only the user's own list names are put in the reply, never other text.
"""

import re

import tracker_lists

NO_LIST = "I found no such list. Say which list to rename, for example: rename my groceries list to Shopping."
NO_NAME = "What should the list be called? For example: rename my groceries list to Shopping."
SAME = "That list already has that name."
_POLITE = r"^(?:(?:please|can you|can yo|could you|i want to|i need to|i would like to)\s+)*"
_RENAME = re.compile(
    _POLITE + r"rename\s+(?:(?:my|the)\s+)?(?P<old>.+?)\s+(?:to|as|into)\s+(?:be\s+)?(?:called\s+|named\s+)?(?P<new>.+)$",
    re.IGNORECASE,
)
_CHANGE_NAME = re.compile(
    _POLITE + r"(?:change|update|edit)\s+(?:the\s+)?name\s+of\s+(?:(?:my|the)\s+)?(?P<old>.+?)\s+(?:to|as|into)\s+"
    r"(?:be\s+)?(?:called\s+|named\s+)?(?P<new>.+)$",
    re.IGNORECASE,
)
_CALL = re.compile(_POLITE + r"call\s+(?:(?:my|the)\s+)?(?P<old>.+?\s(?:list|checklist))\s+(?P<new>[^,]+)$", re.IGNORECASE)
_JOURNAL = re.compile(r"\b(?:journal|diary)\b", re.IGNORECASE)
_LIST_WORD = re.compile(r"\s+(?:check\s?list|list)$", re.IGNORECASE)


def _single(name: str) -> str:
    """"groceries" and "grocery" are one name."""

    name = name.casefold()

    return re.sub(r"(?:ies|y)$", "i", name) if name.endswith(("ies", "y")) else name.removesuffix("s")


def read(message: str) -> tuple[str, str] | None:
    """(the old name, the new name) as typed, or None when this is not a rename
    of a list. A journal is left to the journal rule."""

    text = " ".join((message or "").split()).rstrip(".!")

    for pattern in (_RENAME, _CHANGE_NAME, _CALL):
        found = pattern.match(text)

        if found and not _JOURNAL.search(found["old"]):
            new = found["new"].strip(" \"'“”‘’")

            return found["old"].strip(" \"'“”‘’"), new

    return None


def reply(user_id: str, message: str) -> str | None:
    """The fixed reply when this message renames a list, else None. May rename."""

    asked = read(message)

    if asked is None:
        return None

    old, new = asked
    wanted = _single(_LIST_WORD.sub("", old).strip())
    lists = tracker_lists.all_lists(user_id)
    found = next((entry for entry in lists if _single(entry["name"]) == wanted), None)

    if found is None:
        return NO_LIST

    name = tracker_lists.clean_name(new)

    if not name:
        return NO_NAME

    if len(name) > tracker_lists.MAX_NAME_CHARS:
        return f"A list name can be at most {tracker_lists.MAX_NAME_CHARS} characters."

    if name == found["name"]:
        return SAME

    if any(entry["id"] != found["id"] and entry["name"].casefold() == name.casefold() for entry in lists):
        return f'You already have a list called "{name}".'

    if tracker_lists.rename_list(user_id, found["id"], name) is None:
        return "I could not rename that list."

    return f'Done. "{found["name"]}" is now called "{name}".'
