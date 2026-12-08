"""Reading a request to make a Tracker list, by code: no model call.

"add a new list" -> ask the name -> ask whether it is a checklist -> create.
What the message already says is not asked again.
"""

import re

import tracker_lists

NAME_QUESTION = "What should the new list be called?"
CANCELLED = "Okay, I did not create a list."
MAX_ANSWER_CHARS = 60

_CHECK_QUESTION = (
    'Should "{name}" be a checklist? A checklist lets you tick items off as you get them done, '
    "which suits shopping or to-do items. Reply yes or no."
)
_CHECK_ASKED = re.compile(r'^Should "(?P<name>[^"]+)" be a checklist\?')

_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you|i want to|i need to|i want you to|let'?s)\s+)*"
    r"(?:create|make|add|start|set up)\s+(?:me\s+)?(?:(?:a|an)\s+)?(?:new\s+)?"
    r"(?P<words>(?:(?:tracker|workout|gym|exercise|spending|expense|shopping|check)\s+)*)"
    r"(?P<noun>checklist|list)(?:\s+(?:in|on)\s+(?:the\s+|my\s+)?tracker)?(?P<rest>.*)$",
    re.IGNORECASE,
)
_ADD = re.compile(
    r"^(?:(?:please|can you|could you|i want to|i need to|i would like to)\s+)*add\s+(?P<what>.+?)\s+"
    r"(?:to|on|in|into)\s+(?:the\s+|my\s+)?(?P<list>.+?)\s+list$",
    re.IGNORECASE,
)
_SOME_ITEM = re.compile(r"^(?:(?:a|an|some|one)\s+)?(?:new\s+)?(?:items?|things?|something)$", re.IGNORECASE)
_TYPOS = re.compile(r"\b(?:lsit|lits|lis t)\b", re.IGNORECASE)
_NOT_CHECKLIST = re.compile(r"[\s,]*\b(?:(?:but|and)\s+)?(?:not|no|without)\s+(?:a\s+)?check\s?list$", re.IGNORECASE)
_CHECKLIST = re.compile(
    r"[\s,]*\b(?:(?:and\s+)?(?:make it|as|with)\s+)?(?:a\s+)?(?:check\s?list|tick[\s-]?off(?:\s+list)?|to-?do\s+list)$",
    re.IGNORECASE,
)
_YES = {"yes", "yeah", "yep", "sure", "ok", "okay", "yes please", "checklist", "a checklist", "yes checklist"}
_NO = {"no", "nope", "no thanks", "not a checklist", "normal", "a normal list", "no checklist"}
_CANCEL = {"cancel", "never mind", "nevermind", "stop", "forget it"}


def _clean(text: str) -> str:
    return _TYPOS.sub("list", " ".join(text.split()).rstrip(".!"))


def _without_checklist(text: str) -> tuple[str, bool | None]:
    """The text with a trailing "checklist" taken off, and what it said."""

    for pattern, said in ((_NOT_CHECKLIST, False), (_CHECKLIST, True)):
        found = pattern.search(text)

        if found:
            return text[: found.start()], said

    return text, None


def _name(text: str) -> str:
    name = text.replace('"', "").strip(" ,:'")

    return name[:1].upper() + name[1:]


def read_request(message: str) -> dict | None:
    """{"name", "checklist", "kind"} for a request to make a list, else None.
    A name or checklist not said is None. "a list of movies" is not a request."""

    found = _REQUEST.match(_clean(message))

    if not found:
        return None

    words = found["words"].casefold().split()
    rest, checklist = _without_checklist(found["rest"])
    rest = rest.strip(" ,")
    name = None

    if rest:
        called = re.match(r"^(?:called|named)\s+(.+)$", rest, re.IGNORECASE)

        # "a new list shopping list": the second "... list" is its name
        bare = re.match(r"^(?!(?:of|for|in|on|with|about|to)\b)([\w' -]{1,40}?)\s+list$", rest, re.IGNORECASE)

        if called:
            name = _name(called[1]) or None
        elif bare and re.search(r"\bnew\b", message, re.IGNORECASE):
            name = _name(bare[1])
            words += bare[1].casefold().split()
        else:
            return None

    if found["noun"].casefold() == "checklist" or "check" in words or "shopping" in words:
        checklist = True if checklist is None else checklist

    kind = "spending"

    if checklist is not True and {"workout", "gym", "exercise"} & set(words):
        kind, checklist = "workout", False

    return {"name": name, "checklist": checklist, "kind": kind}


def read_add(message: str) -> tuple[str, str] | None:
    """(what to add, the list's name) for "add ... to the X list". What is ""
    when no item is named ("add an item")."""

    found = _ADD.match(_clean(message))

    if not found:
        return None

    what = found["what"].strip()

    return ("" if _SOME_ITEM.match(what) else what), found["list"].strip()


def plain_items(text: str) -> list[str]:
    """"milk, eggs and rice" as items; [] when it has a number or is a sentence."""

    items = [part.strip(" .!").casefold() for part in re.split(r",|\band\b", _clean(text)) if part.strip(" .!")]

    if any(char.isdigit() for char in text) or "?" in text or any(len(item.split()) > 3 or len(item) > 40 for item in items):
        return []

    return items


def _create(user_id: str, name: str, kind: str, checklist: bool) -> str:
    if tracker_lists.create_list(user_id, name, kind, checklist) is None:
        return _refusal(user_id, name) or "I could not create that list."

    what = "workout list" if kind == "workout" else "checklist" if checklist else "list"

    return f'Done. I created the {what} "{name}". You can find it on the Tracker page.'


def _refusal(user_id: str, name: str) -> str | None:
    """Why a list with this name cannot be made, if it cannot."""

    if len(name) > tracker_lists.MAX_NAME_CHARS:
        return f"A list name can be at most {tracker_lists.MAX_NAME_CHARS} characters."

    lists = tracker_lists.all_lists(user_id)

    if any(entry["name"].casefold() == name.casefold() for entry in lists):
        return f'You already have a list called "{name}".'

    if len(lists) >= tracker_lists.MAX_LISTS_PER_USER:
        return "You have the most lists allowed. Delete one on the Tracker page first."

    return None


def _next(user_id: str, wanted: dict) -> str:
    """Ask for what is still missing, or create the list."""

    if wanted["name"] is None:
        return NAME_QUESTION

    refusal = _refusal(user_id, wanted["name"])

    if refusal:
        return refusal

    if wanted["checklist"] is None:
        return _CHECK_QUESTION.format(name=wanted["name"])

    return _create(user_id, wanted["name"], wanted["kind"], wanted["checklist"])


def reply(user_id: str, message: str, history: list[dict]) -> str | None:
    """The fixed reply when this message is about making a list, else None.
    May create the list. `history` is the last messages before this one."""

    wanted = read_request(message)

    if wanted:
        return _next(user_id, wanted)

    answer = _clean(message)

    if not answer or len(answer) > MAX_ANSWER_CHARS or "?" in answer or not history:
        return None

    last = history[-1]

    if last["role"] != "assistant":
        return None

    asked = _CHECK_ASKED.match(last["content"])
    word = answer.casefold().replace(",", "")

    if last["content"] != NAME_QUESTION and not asked:
        return None

    if word in _CANCEL:
        return CANCELLED

    if asked:
        if word not in _YES | _NO:
            return None

        return _create(user_id, asked["name"], "spending", word in _YES)

    # the name: what the first request said about the kind of list still counts
    before = read_request(history[-2]["content"]) if len(history) > 1 else None
    wanted = before or {"checklist": None, "kind": "spending"}
    text, said = _without_checklist(re.sub(r"^(?:call it|name it|it'?s)\s+", "", answer, flags=re.IGNORECASE))
    name = _name(text)

    if not name:
        return None

    if said is not None:
        wanted = {**wanted, "checklist": said, "kind": "spending"}

    return _next(user_id, {**wanted, "name": name})
