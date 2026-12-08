"""Deleting and ticking off from chat, by code: no model call.

A deletion is only described first. It happens when the very next message is
"yes": the request is then read again and, if it still means the same things,
carried out. Ticking an item off can be undone, so it happens at once.
"""

import re
from datetime import date

import journal_repo
import journal_update
import tracker_lists
import tracker_repo

CONFIRM = 'This cannot be undone. Reply "yes" to delete, or "no" to keep it.'
KEPT = "Okay, nothing was deleted."
CHANGED = "That changed since I asked, so nothing was deleted. Please ask again."
_YES = {"yes", "yes delete", "yes please", "yes delete it", "delete", "confirm", "yes confirm"}
_NO = {"no", "nope", "cancel", "keep it", "no thanks", "never mind", "stop", "don't", "dont"}
_PREFIX = r"^(?:(?:please|can you|can yo|could you|i want to|i need to)\s+)*"
_DELETE = re.compile(_PREFIX + r"(delete|remove|erase|clear|empty)\s+(.+)$")
_TICK = re.compile(_PREFIX + r"(mark|tick|check off|untick|uncheck|unmark)\s+(?:off\s+)?(.+)$")
_JOURNAL = re.compile(r"\b(?:journal|diary|entry|entries)\b")
_RECORD_WORDS = r"(?:expense|record|item|log|workout)s?"
_EVERYTHING = date(1900, 1, 1)
_MAX_SHOWN = 5


def _clean(text: str) -> str:
    return " ".join(text.casefold().split()).strip(" ?.!")


def _single(name: str) -> str:
    return re.sub(r"(?:ies|y)$", "i", name) if name.endswith(("ies", "y")) else name.removesuffix("s")


def _show(names: list[str]) -> str:
    more = f" and {len(names) - _MAX_SHOWN} more" if len(names) > _MAX_SHOWN else ""

    return ", ".join(names[:_MAX_SHOWN]) + more


def _list_in(rest: str, lists: list[dict]) -> tuple[dict | None, str]:
    """(the list a command names, the command without it)."""

    for entry in sorted(lists, key=lambda item: -len(item["name"])):
        name = entry["name"].casefold()

        for form in {name, _single(name)}:
            found = re.search(rf"(?:\b(?:from|in|on|of)\s+)?(?:\b(?:the|my)\s+)?(?<!\w){re.escape(form)}(?!\w)(?:\s+list)?", rest)

            if found:
                return entry, " ".join((rest[: found.start()] + rest[found.end():]).split())

    return None, rest


def _records(user_id: str, list_id: str | None = None) -> list[dict]:
    return tracker_repo.list_records(user_id, None, None, None, 100000, list_id=list_id)["items"]


def _label(record: dict) -> str:
    amount = ""

    if record["amount"]:
        number = f"{record['amount']:f}"
        number = number.rstrip("0").rstrip(".") if "." in number else number
        amount = f" {number} {record['unit']}".rstrip()

    return f"{record['category']}{amount} ({record['date'].day} {record['date']:%b})"


def _journal(user_id: str, rest: str, today: date):
    """(what would be deleted, how to delete it), or a plain reply."""

    words = set(rest.split())
    named = journal_update._DAY_WORDS.search(rest)
    period = journal_update._period(named[0], today) if named else None

    if named and period is None:
        return journal_update.NO_DAY

    every = "all" in words or "entries" in words
    first, last = period or (_EVERYTHING, today)
    days = journal_repo.days_with_entries(user_id, first, last)

    if not days:
        return journal_update.NO_DAY if named else "You have no journal entries."

    if not every:
        first = last = days[0]  # the one day meant: the named one, else the newest

    entries = journal_repo.ids_between(user_id, first, last)

    if not entries:
        return journal_update.NO_DAY

    shown = _show([f"{e['date'].day} {e['date']:%b %Y}: {e['preview']}" for e in entries])
    count = f"{len(entries)} journal entr{'y' if len(entries) == 1 else 'ies'}"

    def run():
        for entry in entries:
            journal_repo.delete_entry(user_id, entry["id"])

        return f"Deleted {count}."

    return f"Delete {count}? {shown}", run


def _tracker(user_id: str, verb: str, rest: str):
    lists = tracker_lists.all_lists(user_id)
    chosen, left = _list_in(rest, lists)
    says_list = bool(re.search(r"\blist\b", rest))

    # "the last expense" is one record, not the list called "Expenses"
    if chosen and not says_list and re.search(r"\b(?:last|latest)\s+(?:expense|record|item|log|workout)\b", rest):
        chosen, left = None, rest

    words = [w for w in left.split() if w not in ("the", "my", "from", "in", "of", "a", "an", "tracker")]
    everything = bool(words) and all(re.fullmatch(rf"all|every|everything|{_RECORD_WORDS}", w) for w in words)

    if chosen and (everything or (not words and (verb in ("clear", "empty") or not says_list))):
        found = _records(user_id, chosen["id"])

        if not found:
            return f'"{chosen["name"]}" is already empty.'

        def empty():
            tracker_lists.clear_list(user_id, chosen["id"])
            return f'Emptied "{chosen["name"]}".'

        return f'Delete all {len(found)} records in "{chosen["name"]}"? The list stays. {_show([_label(r) for r in found])}', empty

    if chosen and not words:
        def drop():
            tracker_lists.delete_list(user_id, chosen["id"])
            return f'Deleted the list "{chosen["name"]}".'

        return f'Delete the list "{chosen["name"]}" and its {chosen["count"]} records?', drop

    if not chosen and rest.endswith(" list"):
        return "I found no list with that name, so nothing was deleted."

    says_record = bool(re.search(rf"\b{_RECORD_WORDS}\b", left))
    thing = " ".join(w for w in words if not re.fullmatch(_RECORD_WORDS, w))
    found = _records(user_id, chosen["id"] if chosen else None)

    if thing in ("last", "latest", "last one") and says_record:
        found = found[:1]
    elif thing and (chosen or says_record):
        found = [r for r in found if _single(r["category"]) == _single(thing)]
    else:
        return None  # not about the Tracker

    if not found:
        return "I found no matching record, so nothing was deleted."

    count = f"{len(found)} record{'' if len(found) == 1 else 's'}"

    def remove():
        for record in found:
            tracker_repo.delete_record(user_id, record["id"])

        return f"Deleted {count}."

    return f"Delete {count}? {_show([_label(r) for r in found])}", remove


def _tick(user_id: str, verb: str, rest: str) -> str | None:
    done = not verb.startswith("un")

    if verb == "mark":
        said = re.search(r"\s+(?:as\s+)?(not done|undone|done|off|bought|complete[d]?)\b", rest)

        if not said:
            return None

        done = said[1] not in ("not done", "undone")
        rest = rest[: said.start()] + rest[said.end():]

    lists = tracker_lists.all_lists(user_id)
    chosen, left = _list_in(rest, lists)
    checklists = {e["id"]: e for e in lists if e.get("checklist") and (not chosen or e["id"] == chosen["id"])}

    if not checklists:
        return "Only items on a checklist can be ticked off."

    found = [r for r in _records(user_id) if r["list_id"] in checklists]
    wanted = {_single(w.strip()) for w in re.split(r",|\band\b", left) if w.strip()}

    if wanted - {"all", "everything", "all item", "it"}:
        found = [r for r in found if _single(r["category"]) in wanted]
    elif not chosen:
        return "Which list? For example: tick off all in groceries."

    if not found:
        return "I found no such item on a checklist."

    for record in found:
        tracker_repo.set_done(user_id, record["id"], done)

    return f"{'Ticked off' if done else 'Unticked'}: {_show([r['category'] for r in found])}."


def _plan(user_id: str, text: str, today: date):
    found = _DELETE.match(text)

    if not found:
        return None

    verb, rest = found[1], found[2]

    if _JOURNAL.search(rest) and not re.search(r"\b(?:expense|record|list)s?\b", rest):
        return _journal(user_id, rest, today)

    return _tracker(user_id, verb, rest)


def reply(user_id: str, message: str, history: list[dict], today: date) -> str | None:
    """The fixed reply when this message deletes or ticks something, else
    None. `history` is the last two messages before this one."""

    text = _clean(message)
    asked = len(history) > 1 and history[-1]["role"] == "assistant" and history[-1]["content"].endswith(CONFIRM)

    if asked and text.replace(",", "") in _NO:
        return KEPT

    if asked and text.replace(",", "") in _YES:
        plan = _plan(user_id, _clean(history[-2]["content"]), today)

        if not isinstance(plan, tuple):
            return plan or KEPT

        question = f"{plan[0]}\n\n{CONFIRM}"

        return plan[1]() if question == history[-1]["content"] else CHANGED

    ticked = _TICK.match(text)

    if ticked:
        return _tick(user_id, ticked[1], ticked[2])

    plan = _plan(user_id, text, today)

    return f"{plan[0]}\n\n{CONFIRM}" if isinstance(plan, tuple) else plan
