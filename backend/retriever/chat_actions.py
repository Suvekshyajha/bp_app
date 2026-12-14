"""Deleting and ticking off from chat, by code: no model call.

A deletion is only described first. It happens when the very next message is
"yes": the request is then read again and, if it still means the same things,
carried out. Ticking an item off can be undone, so it happens at once.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

import journal_repo
import journal_update
import memory_chat
import tracker_budget
import tracker_budget_chat
import tracker_lists
import tracker_parse
import tracker_repo
import tracker_tick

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


_PRICE_TAIL = re.compile(
    r"\s+(?:priced|costing|worth|at|for|of|that (?:is|costs|cost)|which (?:is|costs|cost)|with price)\s+"
    r"(?:rs\.?\s*|[$€£]\s*)?(?P<price>\d[\d,]*(?:\.\d+)?)(?:\s*[a-z]{1,8})?$"
)


def _split_price(text: str) -> tuple[str, Decimal | None]:
    """("milk", 70) for "milk priced 70"; the text as it was, and None, with no price in it."""

    found = _PRICE_TAIL.search(text)

    if not found:
        return text, None

    try:
        return text[: found.start()], Decimal(found["price"].replace(",", ""))
    except InvalidOperation:
        return text, None


def _tracker(user_id: str, verb: str, rest: str):
    lists = tracker_lists.all_lists(user_id)
    chosen, left = _list_in(rest, lists)
    says_list = bool(re.search(r"\blist\b", rest))

    # "the last expense" is one record, not the list called "Expenses"
    if chosen and not says_list and re.search(r"\b(?:last|latest)\s+(?:expense|record|item|log|workout)\b", rest):
        chosen, left = None, rest

    # "milk priced 70": which of several records of one name is meant
    left, price = _split_price(left)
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
    elif thing and (chosen or says_record or price is not None):
        found = [r for r in found if _single(r["category"].casefold()) == _single(thing)]
    else:
        return None  # not about the Tracker

    if price is not None:
        found = [r for r in found if r["amount"] == price]

    if not found:
        return "I found no matching record, so nothing was deleted."

    count = f"{len(found)} record{'' if len(found) == 1 else 's'}"

    def remove():
        for record in found:
            tracker_repo.delete_record(user_id, record["id"])

        return f"Deleted {count}."

    return f"Delete {count}? {_show([_label(r) for r in found])}", remove


def tick(user_id: str, verb: str, rest: str) -> tuple[str, list[str]] | None:
    """Tick or untick what a message names: (the reply, the ids of the budgeted
    lists whose card to show), or None when the message is not about ticking."""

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
        return "Only items on a checklist can be ticked off.", []

    pool = [r for r in _records(user_id) if r["list_id"] in checklists]
    named = [(name, every) for name, every in _asked_names(left) if name not in _WHOLE]

    if not named:
        if not chosen:
            return "Which list? For example: tick off all in groceries.", []

        return tracker_tick.apply(user_id, pool, done) if pool else ("I found no such item on a checklist.", [])

    taken: dict[str, dict] = {}
    notes: list[str] = []
    already: list[str] = []

    for name, every in named:
        same = [r for r in pool if tracker_tick.key(r["category"]) == name]
        ready = [r for r in same if r["done"] != done]

        if not same:
            continue

        if not ready:
            already.append(same[0]["category"])
            continue

        if every or len(ready) == 1:
            take = ready
        else:
            # The newest first: the oldest is ticked, the newest is unticked
            take = [ready[-1]] if done else [ready[0]]
            notes.append(
                f'There are {len(ready)} "{ready[0]["category"]}" items, so I {"ticked" if done else "unticked"} '
                f'the {"oldest" if done else "newest"}. Say "{verb} all {ready[0]["category"]}" for all of them.'
            )

        taken.update({r["id"]: r for r in take})

    if already:
        be = "is" if len(already) == 1 else "are"
        notes.append(f"{_show(already)} {be} already ticked." if done else f"{_show(already)} {be} not ticked.")

    if not taken:
        return " ".join(notes) if notes else "I found no such item on a checklist.", []

    text, list_ids = tracker_tick.apply(user_id, list(taken.values()), done)

    return " ".join([text, *notes]), list_ids


_WHOLE = {"all", "everything", "all item", "it"}
_POLITE_END = re.compile(r"(?:\s+(?:for me|for us|please|pls|now|thanks|thank you|off|too|as well|already|right now|ok|okay))+$")
_EVERY = re.compile(r"^(?:all|both|every|each)\s+(?:of\s+)?(?:the\s+|my\s+)?")


def _asked_names(left: str) -> list[tuple[str, bool]]:
    """The items a tick names, each as (its name in one form, whether "all" came before it)."""

    names = []

    for part in re.split(r",|\band\b|&", _POLITE_END.sub("", left.strip())):
        part = part.strip()

        if not part:
            continue

        if _single(part) in _WHOLE:
            names.append((_single(part), True))
            continue

        every = bool(_EVERY.match(part))
        names.append((tracker_tick.key(_ARTICLE.sub("", _EVERY.sub("", part))), every))

    return names


def _tick(user_id: str, verb: str, rest: str) -> str | None:
    found = tick(user_id, verb, rest)

    return found[0] if found else None


def _plan(user_id: str, text: str, today: date):
    remembered = memory_chat.plan(user_id, text)  # "delete my memory about tea"

    if remembered is not None:
        return remembered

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


# ---------- Ticking and buying, with a card when the list has a budget ----------

_BOUGHT = re.compile(
    r"^(?:(?:and|also|just|already|now|i|we|have|had|ive|i've)\s+)*(?:bought|purchased|picked up|got)\s+(?P<rest>.+)$"
)
_PRICED = re.compile(
    r"^(?P<what>.+?)\s+(?:for|at|@)\s+(?:rs\.?\s*|[$€£]\s*)?(?P<price>-?\d[\d,]*(?:\.\d+)?)(?:\s*(?P<unit>[a-z]{1,8}))?$"
)
_ARTICLE = re.compile(r"^(?:the|some|a|an|my)\s+")
# A tick said along with something to save ("tick eggs and add milk 30") is read elsewhere
_MIXED = re.compile(r"\d|\badd\b")
MAX_BOUGHT_NAMES = 10


def tick_request(message: str) -> tuple[str, str] | None:
    """(verb, the rest) when the message starts with a tick or untick command."""

    found = _TICK.match(_clean(message))

    return (found[1], found[2]) if found else None


def concerns_ticking(message: str, history: list[dict]) -> bool:
    """Whether this message may tick or buy an item, or answers "How much was
    the milk?". No database, so it is cheap."""

    text = _clean(message)
    last = history[-1] if history and history[-1]["role"] == "assistant" else None

    return bool(
        _TICK.match(text) or _BOUGHT.match(text) or _SET_PRICE.match(text) or (last and tracker_tick.PRICE_ASKED.search(last["content"]))
    )


def _checklist_ids(user_id: str) -> set[str]:
    return {entry["id"] for entry in tracker_lists.existing(user_id) if entry.get("checklist")}


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def bought(user_id: str, message: str) -> tuple[str, list[str]] | None:
    """"I bought milk" ticks the item `milk` of a checklist (the oldest, when
    there are several); "I bought milk for 60 rs" also sets what it cost. None
    unless every name is an item still to buy on a checklist, so "I bought milk
    for 60" with no such item stays an ordinary expense."""

    found = _BOUGHT.match(_clean(message))

    if not found:
        return None

    priced = _PRICED.match(found["rest"])
    what, price, unit = (priced["what"], priced["price"], priced["unit"]) if priced else (found["rest"], None, None)
    names = [_single(_ARTICLE.sub("", part.strip())) for part in re.split(r",|\band\b|&", what) if part.strip()]

    if not names or len(names) > MAX_BOUGHT_NAMES or (price is not None and len(names) != 1):
        return None

    checklists = _checklist_ids(user_id)
    pending = [r for r in _records(user_id) if r["list_id"] in checklists and not r["done"]]
    chosen: dict[str, dict] = {}

    for name in names:
        same = [r for r in pending if _single(r["category"].casefold()) == name]

        if not same:
            return None

        chosen[same[-1]["id"]] = same[-1]  # newest first, so the last is the oldest

    amount = None

    if price is not None:
        amount = _decimal(price)

        if amount is None or amount < 0:
            return tracker_tick.BAD_PRICE, []

    return tracker_tick.apply(user_id, list(chosen.values()), True, amount, unit if unit in tracker_budget_chat.UNITS else None)


def answered_price(user_id: str, message: str, history: list[dict]) -> tuple[str, list[str]] | None:
    """The answer to "How much was the milk?": it sets the price and ticks the item."""

    last = history[-1] if history and history[-1]["role"] == "assistant" else None
    asked = tracker_tick.PRICE_ASKED.search(last["content"]) if last else None

    if not asked:
        return None

    amount, unit = tracker_budget_chat.read_number_answer(message)

    if amount is None:
        return None

    if amount < 0:
        return tracker_tick.BAD_PRICE, []

    name, checklists = _single(asked["name"].strip().casefold()), _checklist_ids(user_id)
    waiting = [
        r for r in _records(user_id)
        if r["list_id"] in checklists and not r["done"] and r["amount"] <= 0 and _single(r["category"].casefold()) == name
    ]

    if not waiting:
        return None

    return tracker_tick.apply(user_id, [waiting[-1]], True, amount, unit)


_SET_PRICE = re.compile(
    _PREFIX + r"(?P<verb>(?:set|change|update|make|put|fix)\s+)?(?:the\s+|my\s+)?(?:price|cost)\s+(?:of|for)\s+"
    r"(?P<what>.+?)(?:\s+(?:too|to|at|as|is|was)\b|\s*[=:])\s*(?P<value>.+)$"
)
_WHICH_ONE = re.compile(
    r"^(?P<name>.+?)\s+(?:priced|costing|worth|at|of|for|that (?:is|costs|cost)|which (?:is|costs|cost))\s+"
    r"(?:rs\.?\s*|[$€£]\s*)?(?P<old>\d[\d,]*(?:\.\d+)?)(?:\s*[a-z]{1,8})?$"
)


def set_price(user_id: str, message: str) -> tuple[str, list[str]] | None:
    """"set the price of milk to 60": the price of one checklist item. None
    when the user has no checklist, so it stays ordinary chat. A price may be 0;
    a negative or a word is refused, and so is an item that does not exist."""

    found = _SET_PRICE.match(_clean(message))

    if not found:
        return None

    checklists = _checklist_ids(user_id)

    if not checklists:
        return None

    which = _WHICH_ONE.match(found["what"].strip())
    what = which["name"] if which else found["what"].strip()
    name = tracker_tick.key(_ARTICLE.sub("", what))
    same = [r for r in _records(user_id) if r["list_id"] in checklists and tracker_tick.key(r["category"]) == name]

    if which:
        old = _decimal(which["old"])
        same = [r for r in same if r["amount"] == old]

    if not same:
        # "the price of bitcoin is 5000" is talk; only "set the price of ..." is a command
        return (f'I found no item called "{what}" on a checklist.', []) if found["verb"] else None

    amount, unit = tracker_budget_chat.read_number_answer(found["value"])

    if amount is None:
        return tracker_tick.NOT_A_PRICE, []

    if amount < 0 or tracker_parse.check_amount(format(amount, "f"), allow_zero=True) is None:
        return tracker_tick.BAD_PRICE, []

    if len(same) > 1:
        shown = ", ".join(f"{r['amount']:f}".rstrip("0").rstrip(".") or "0" for r in same[:5])

        return f'There are {len(same)} "{same[0]["category"]}" items (priced {shown}). Say which one, for example: set the price of {same[0]["category"]} priced {shown.split(", ")[0]} to {found["value"].strip()}.', []

    record = same[0]
    tracker_repo.update_record(user_id, record["id"], amount=amount, **({"unit": unit} if unit else {}))
    set_to = tracker_budget.money(amount, unit or record["unit"])
    where, list_ids = tracker_tick.status_text(user_id, [record["list_id"]])

    return " ".join([f"The price of {record['category']} is now {set_to}.", where]).strip(), list_ids


def documents_tick_reply(user_id: str, message: str, history: list[dict]) -> dict | None:
    """With documents chosen, "tick jam" and "I bought milk" are still read when they name an
    item of a checklist; every other message is left to the documents."""

    request = tick_request(message)

    if request:
        said = _clean(request[1])
        words = {tracker_tick.key(word) for word in re.findall(r"[\w'-]+", said)}
        pool = [r for r in _records(user_id) if r["list_id"] in _checklist_ids(user_id)]

        if not any(tracker_tick.key(r["category"]) in words or tracker_tick.key(r["category"]) in tracker_tick.key(said) for r in pool):
            return None

    return tick_reply(user_id, message, history) if request or _BOUGHT.match(_clean(message)) else None


def tick_reply(user_id: str, message: str, history: list[dict]) -> dict | None:
    """{"text", "list_ids"} when this message ticks or buys an item or answers
    the question about a price, else None. `history` is the messages before it."""

    found = answered_price(user_id, message, history)

    if found is None:
        found = set_price(user_id, message)

    if found is None:
        request = tick_request(message)

        if request and not _MIXED.search(_clean(message)):
            found = tick(user_id, *request)

    if found is None:
        found = bought(user_id, message)

    return {"text": found[0], "list_ids": found[1]} if found else None
