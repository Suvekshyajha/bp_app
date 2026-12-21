"""Which table of totals a message asks for: "listwise", "itemwise", "in which list how much", "per item".

Words only, no model: a total question that says how it wants the numbers split is read here, and the
numbers themselves come from the records service (tracker_table.py makes the table from them).

    list  - one row per list                   ("show my total listwise", "how much in each list")
    item  - one row per item, with its list    ("total itemwise", "per category")
    both  - the item table, then the list one  ("listwise and itemwise", "as a table", "break it down")

A view word alone is never enough: the message must also be a question about totals (asks()), so
"show my lists" or "which list is my budget in?" are left to the other readers.
"""

import re

import journal_dates

LIST, ITEM, BOTH = "list", "item", "both"
MAX_MESSAGE_CHARS = 200

_ITEM_NOUN = r"(?:items?|categor(?:y|ies))"
_MY = r"(?:(?:my|the|all my|all the|all|these|those)\s+)?"

# "listwise", "list wise", "list-wise", "lists wise", "listwize", "list by list", "per list", "which list"
_LIST = re.compile(
    r"\blists?\s*-?\s*wi[sz]e\b"
    r"|\blist\s+(?:by|after|and)\s+list\b"
    rf"|\b(?:per|by)\s+{_MY}lists?\b"
    rf"|\b(?:each|every)\s+(?:of\s+)?{_MY}lists?\b"
    rf"|\bacross\s+{_MY}lists?\b"
    r"|\b(?:which|what)\s+lists?\b"
)
_ITEM = re.compile(
    rf"\b{_ITEM_NOUN}\s*-?\s*wi[sz]e\b"
    r"|\bitem\s+(?:by|after|and)\s+item\b"
    rf"|\b(?:per|by)\s+{_MY}{_ITEM_NOUN}\b"
    rf"|\b(?:each|every)\s+(?:of\s+)?{_MY}{_ITEM_NOUN}\b"
    rf"|\b(?:which|what)\s+{_ITEM_NOUN}\b"
)
# No split named, but a table or a breakdown wanted
_TABLE = re.compile(r"\btables?\b|\bbreak\s*-?\s*downs?\b|\bbreak\s+(?:it|that|this|them)\s+down\b")

# How to order the rows when the message says "most" or "least"
_HIGH = re.compile(r"\b(?:most|highest|biggest|largest|top|maximum|max|greatest)\b")
_LOW = re.compile(r"\b(?:least|lowest|smallest|minimum|min|fewest)\b")

# "show them listwise" after naming some lists: the lists are "them", the total is understood. Only the
# "-wise" forms count, so "which list are those in?" stays a plain question.
_WISE = re.compile(rf"\blists?\s*-?\s*wi[sz]e\b|\b{_ITEM_NOUN}\s*-?\s*wi[sz]e\b")
_THEM = re.compile(r"\b(?:them|those|these)\b")

_CUE = re.compile(
    r"\b(?:totals?|sum|how much|how many|spen[dt]|spending|expenses?|costs?|paid|pay|earn(?:ed)?"
    r"|ran|run|walk(?:ed)?|read|worked?|trained?|exercis\w*)\b"
)
# "table" and "breakdown" alone are weak ("how much is a table?"): they also need words about the user's own totals
_OWN = re.compile(
    r"\b(?:totals?|sum|spen[dt]|spending|expenses?|paid|earn(?:ed)?|ran|run|walk(?:ed)?|worked?|trained?|exercis\w*)\b"
)
_OPENER = re.compile(
    r"^(?:(?:please|hey|so|and|ok|okay|now|also|can you|could you|can i|i want(?: to)?|i need(?: to)?"
    r"|i would like(?: to)?|i'd like(?: to)?|let me)\s+)*"
    r"(?:show|see|give|tell|display|get|list|print|make|create|generate|what|which|how|in (?:which|what|each|every)"
    r"|per|by|total|totals|sum|table|breakdown|break|for (?:each|every))\b"
)


def _norm(message: str) -> str:
    return " ".join(re.sub(r"[^\w\s'-]", " ", (message or "").lower()).split())


def read(message: str) -> str | None:
    """"list", "item", "both" or None for how the message wants the totals split."""

    text = _norm(message)
    by_list, by_item = _LIST.search(text) is not None, _ITEM.search(text) is not None

    if by_list and by_item:
        return BOTH

    if by_list:
        return LIST

    if by_item:
        return ITEM

    return BOTH if _TABLE.search(text) else None


def order(message: str) -> str | None:
    """"high" for "most", "biggest" ..., "low" for "least", "smallest" ...; None when neither (or both)."""

    text = _norm(message)
    high, low = _HIGH.search(text) is not None, _LOW.search(text) is not None

    if high == low:
        return None

    return "high" if high else "low"


def strip(text: str) -> str:
    """The message without the view words, so "total of groceries item wise" leaves "total of groceries"."""

    out = _norm(text)

    for pattern in (_LIST, _ITEM, _TABLE):
        out = pattern.sub(" ", out)

    return " ".join(out.split())


def asks(message: str) -> bool:
    """A question about totals that also says how to split them. A number in it (outside a period like
    "last 7 days") makes it a record being logged, not a question."""

    text = _norm(message)

    if not 0 < len(text) <= MAX_MESSAGE_CHARS or read(text) is None:
        return False

    opens = _OPENER.match(text) or _LIST.match(text) or _ITEM.match(text)  # "listwise total", "per list how much"

    left = strip(text) or text
    refers = _THEM.search(left) is not None and _WISE.search(text) is not None

    if not opens or not (_CUE.search(left) or refers):
        return False

    if _LIST.search(text) is None and _ITEM.search(text) is None and _OWN.search(left) is None:
        return False  # only "table" or "breakdown" named: it must be about totals, not just "how much"

    period = journal_dates.period_words(text)
    without = text.replace(period, " ") if period else text

    return not any(char.isdigit() for char in without)
