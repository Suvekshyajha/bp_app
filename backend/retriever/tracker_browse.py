""""How many lists do I have?" and what is in one, answered from the saved
records. No model call: the totals are added here."""

import re
from decimal import Decimal

import tracker_lists
import tracker_repo
import tracker_workout

MAX_SHOWN = 50
_WHICH = "Which one would you like to see? Reply with its name or number."

_PREFIX = r"(?:(?:please|can you|can yo|could you|i want to)\s+)*"
_ALL = re.compile(
    rf"^{_PREFIX}(?:how many|what|which|show(?: me)?|list)\s+(?:all\s+)?(?:(?:of\s+)?(?:my|the)\s+)?(?:tracker\s+)?lists?"
    r"(?:\s+(?:do\s+)?i\s+have|\s+are\s+there)?(?:\s+(?:on|in)\s+(?:the\s+|my\s+)?tracker)?$"
)
_ALL_OF = r"(?:all\s+(?:of\s+)?)?(?:(?:the\s+)?items?\s+(?:in|on|of)\s+)?(?:the\s+|my\s+)?"
_ONE = re.compile(
    rf"^{_PREFIX}(?:(?:show|open|see|view)(?: me)?|what(?:'s| is| do i have)\s+(?:in|on))\s+{_ALL_OF}(?P<name>.+?)(?P<list>\s+list)?$"
)
_CHOICE = re.compile(r"^(?:(?:show|open|see|view)(?: me)?\s+)?(?:the\s+|my\s+)?(?P<name>.+?)(?:\s+(?:list|one))?$")


def _clean(message: str) -> str:
    return " ".join(message.casefold().split()).rstrip(" ?.!")


def _single(name: str) -> str:
    """"groceries" and "grocery" are one name."""

    return re.sub(r"(?:ies|y)$", "i", name) if name.endswith(("ies", "y")) else name.removesuffix("s")


def _number(value) -> str:
    text = f"{Decimal(str(value)):f}"

    return text.rstrip("0").rstrip(".") if "." in text else text


def _every_list(user_id: str) -> str:
    lists = tracker_lists.all_lists(user_id)
    lines = [f"{n}. {entry['name']} ({entry['count']} item{'' if entry['count'] == 1 else 's'})" for n, entry in enumerate(lists, 1)]

    return f"You have {len(lists)} list{'' if len(lists) == 1 else 's'}:\n\n" + "\n".join(lines) + f"\n\n{_WHICH}"


def _contents(user_id: str, chosen: dict) -> str:
    found = tracker_repo.list_records(user_id, None, None, None, 100000, list_id=chosen["id"])["items"]

    if not found:
        return f'"{chosen["name"]}" is empty.'

    lines, totals = [], {}

    for record in found:
        amount = Decimal(str(record["amount"]))
        money = f"{_number(amount)} {record['unit']}".strip() if amount else ""
        said = ", ".join(part for part in (money, tracker_workout.describe(record.get("detail") or {})) if part)
        lines.append(f"- {record['category']}" + (f": {said}" if said else ""))

        if amount:
            totals[record["unit"]] = totals.get(record["unit"], 0) + amount

    if len(lines) > MAX_SHOWN:
        lines = lines[:MAX_SHOWN] + [f"- and {len(found) - MAX_SHOWN} more on the Tracker page"]

    text = f"**{chosen['name']}**\n\n" + "\n".join(lines)

    if totals:
        text += "\n\nTotal: " + ", ".join(f"{_number(value)} {unit}".strip() for unit, value in totals.items())

    return text


def reply(user_id: str, message: str, history: list[dict]) -> str | None:
    """The fixed reply when this message asks about the lists, else None.
    `history` is the last messages before this one."""

    text = _clean(message)

    if _ALL.match(text):
        return _every_list(user_id)

    asked = bool(history) and history[-1]["role"] == "assistant" and history[-1]["content"].endswith(_WHICH)
    found = _ONE.match(text) or (_CHOICE.match(text) if asked else None)

    if not found:
        return None

    lists = tracker_lists.all_lists(user_id)
    name = found["name"]

    if asked and name.isdigit() and 0 < int(name) <= len(lists):
        return _contents(user_id, lists[int(name) - 1])

    wanted = {_single(name), _single(f"{name} list")}
    chosen = next((entry for entry in lists if _single(entry["name"].casefold()) in wanted), None)

    return _contents(user_id, chosen) if chosen else None
