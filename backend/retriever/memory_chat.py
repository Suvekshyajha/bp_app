"""Deleting or changing a memory (a saved fact about the user) from chat, by
code: no model call.

A memory is found by the words the user types: it counts only when exactly one
memory has all of them, so nothing is guessed. Deleting is described first and
happens when the very next message is "yes" (chat_actions runs that). Changing
one is what the user asked for in their own words, as on the Memories page.
"""

import asyncio
import re

import facts_repo
from facts_store import delete_fact_points

NO_MEMORY = "I found no memory like that."
WHICH = "Which memory? For example: delete my memory about tea."
NO_TEXT = "What should the memory say? For example: change my memory about tea to I like coffee."
FAILED = "I could not change that memory."
SAME = "That memory already says that."
TOO_LONG = f"A memory can be at most {facts_repo.MAX_FACT_CHARS} characters."
MAX_SHOWN = 5

_POLITE = r"^(?:(?:please|can you|can yo|could you|i want to|i need to|i would like to)\s+)*"
_MEM = r"(?:memory|memories|fact|facts)\b"
_LINK = r"\s*(?:about|that|of|saying|says|:)?\s*"
_DEL = re.compile(_POLITE + r"(?:delete|remove|erase|forget)\s+(?:(?:my|the)\s+)?" + _MEM + _LINK + r"(?P<what>.*)$", re.IGNORECASE)
_ALL = re.compile(_POLITE + r"(?:delete|remove|erase|forget|clear)\s+(?:all|every)(?:\s+of)?\s+(?:(?:my|the)\s+)?(?:memories|facts|memory)\b", re.IGNORECASE)
_FORGET = re.compile(_POLITE + r"forget\s+(?:that|about)\s+(?P<what>.+)$", re.IGNORECASE)
_EDIT = re.compile(
    _POLITE + r"(?:change|update|edit|correct|fix)\s+(?:(?:my|the)\s+)?" + _MEM + _LINK + r"(?P<old>.+?)\s+to\s+(?P<new>.+)$",
    re.IGNORECASE,
)
# What a question of ours looks like (chat_actions adds its own "reply yes" line)
_ASKED = re.compile(r'^(?:Delete the memory "|Delete all \d+ of your memories\?)')
_STOP = {
    "the", "a", "an", "my", "that", "i", "i'm", "im", "i've", "ive", "am", "is", "are", "was", "about", "of", "to", "memory",
    "memories", "fact", "facts", "saying", "says", "it", "me", "have", "has", "do", "does", "and", "please", "this", "with",
}


def concerns(message: str, history: list[dict]) -> bool:
    """Whether this message may be about a memory, or answers one of our
    questions. No database, so it is cheap."""

    text = " ".join((message or "").split())

    if any(pattern.match(text) for pattern in (_ALL, _DEL, _EDIT, _FORGET)):
        return True

    last = history[-1] if history and history[-1]["role"] == "assistant" else None

    return bool(last and _ASKED.match(last["content"]))


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w']+", text.casefold()) if w not in _STOP]


def _matches(user_id: str, what: str) -> list[dict]:
    """The user's memories that contain every word of `what`."""

    words = _words(what)

    if not words:
        return []

    return [f for f in facts_repo.list_facts(user_id) if all(w in f["content"].casefold() for w in words)]


def _many(found: list[dict]) -> str:
    shown = "; ".join(f'"{f["content"]}"' for f in found[:MAX_SHOWN])
    more = f" and {len(found) - MAX_SHOWN} more" if len(found) > MAX_SHOWN else ""

    return f"More than one memory fits: {shown}{more}. Say a bit more so I know which one."


def _delete_one(user_id: str, fact: dict):
    def run():
        delete_fact_points([fact["id"]])  # search points first, so a failure can be retried
        facts_repo.delete_facts(user_id, [fact["id"]])

        return "Deleted that memory."

    return f'Delete the memory "{fact["content"]}"?', run


def plan(user_id: str, text: str):
    """What a deletion would do: (the question, how to do it), a plain reply,
    or None when this is not about a memory. `text` is the user's message."""

    if _ALL.match(text):
        every = facts_repo.list_facts(user_id)

        if not every:
            return "You have no memories."

        ids = [f["id"] for f in every]

        def run_all():
            delete_fact_points(ids)
            facts_repo.delete_facts(user_id, ids)

            return f"Deleted {len(ids)} memories."

        return f"Delete all {len(ids)} of your memories?", run_all

    asked = _DEL.match(text)
    said = asked or _FORGET.match(text)

    if not said:
        return None

    what = said["what"].strip(" .!?")

    if not _words(what):
        return WHICH if asked else None

    found = _matches(user_id, what)

    if not found:
        return NO_MEMORY if asked else None  # "forget that, let's go on" is ordinary talk

    return _delete_one(user_id, found[0]) if len(found) == 1 else _many(found)


def _apply_edit(user_id: str, fact_id: str, text: str) -> None:
    import facts  # late: it pulls in the models and the search index

    asyncio.run(facts.edit_user_fact(user_id, fact_id, text))


def edit(user_id: str, message: str) -> str | None:
    """The fixed reply when this message changes a memory, else None. May change one."""

    asked = _EDIT.match(" ".join((message or "").split()).rstrip("."))

    if not asked:
        return None

    new = " ".join(asked["new"].strip(" \"'“”‘’").split())
    found = _matches(user_id, asked["old"].strip(" \"'“”‘’"))

    if not found:
        return NO_MEMORY

    if len(found) > 1:
        return _many(found)

    if not new:
        return NO_TEXT

    if len(new) > facts_repo.MAX_FACT_CHARS:
        return TOO_LONG

    if new == found[0]["content"]:
        return SAME

    try:
        _apply_edit(user_id, found[0]["id"], new)
    except Exception:  # never log the text
        return FAILED

    return f'Done. I changed the memory to "{new}".'
