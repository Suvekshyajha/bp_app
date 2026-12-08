""""How many lists do I have?" and what is in one, answered from the saved
records. No model call: the totals are added here."""

import re
from decimal import Decimal

import tracker_lists
import tracker_repo
import tracker_workout

MAX_SHOWN = 50
_WHICH = "Which one would you like to see? Reply with its name or number."

# Matched on words, not on whole sentences: people ask in many ways
_LOOK = {"show", "see", "view", "open", "display", "check", "tell", "what", "whats", "which", "items", "names", "many", "list"}
# Anything else being asked: leave it to the rest of the chat
_OTHER = {"add", "put", "include", "insert", "create", "make", "new", "delete", "remove", "rename", "clear", "spent", "spend", "paid", "bought",
          "much", "should", "ideas", "suggest", "write", "how's", "python", "work"}
_MAX_WORDS = 12
# What may follow a list's name without changing what is asked: "expenses and total"
_TRAILING = {"and", "with", "the", "its", "total", "totals", "items", "please", "too", "also"}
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


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.replace("'", "").replace("’", ""))


def _asks_for_all(words: list[str]) -> bool:
    """"list names in my tracker", "how many lists do I have"."""

    plural = "lists" in words or ("list" in words and ("names" in words or "many" in words))
    mine = "my" in words or "tracker" in words or "i" in words

    return plural and mine


def _points_at(before: list[str], words: list[str]) -> bool:
    """"show groceries", "whats in groceries": enough without "my" or "list"."""

    shows = before in (["show"], ["show", "me"], ["open"], ["view"], ["see"], ["check"])
    inside = before[-1:] in (["in"], ["inside"]) and words[0] in ("what", "whats", "show")

    return shows or inside


def _named(words: list[str], lists: list[dict]) -> dict | None:
    """The list a request to look at one names: "whats in my groceries list".
    Without the word "list" the name has to end the message, bar words like
    "and total", and "my", "items" or "total" must be said ("my groceries",
    not "my groceries bag")."""

    singles = [_single(word) for word in words]

    for entry in sorted(lists, key=lambda item: -len(item["name"])):
        name = [_single(word) for word in _words(entry["name"].casefold())]

        for start in range(len(singles) - len(name) + 1):
            if singles[start:start + len(name)] != name:
                continue

            after = words[start + len(name):]

            said = {"my", "items", "total", "totals"} & set(words) or _points_at(words[:start], words)

            if after[:1] == ["list"] or (set(after) <= _TRAILING and said):
                return entry

    return None


_HOW_MUCH = re.compile(r"^(?:how much (?:is |do i have )?(?:in|on)|(?:what is the )?total (?:of|in|for))\s+(?:my |the )?(.+?)(?: list)?$")
_RENAME = re.compile(r"^(?:(?:please|can you|can yo|could you|i want to)\s+)*rename\b.*\b(?:list|journal|diary)\b")


def reply(user_id: str, message: str, history: list[dict]) -> str | None:
    """The fixed reply when this message asks about the lists, else None.
    `history` is the last messages before this one."""

    text = _clean(message)
    words = _words(text)
    if _RENAME.match(text):
        return "I can't rename from chat. Use the Tracker or Journal page."

    asked_total = _HOW_MUCH.match(text)

    if asked_total:
        wanted = _single(asked_total[1])
        found_list = next((e for e in tracker_lists.all_lists(user_id) if _single(e["name"].casefold()) == wanted), None)

        if found_list:
            return _contents(user_id, found_list)

    if not words or len(words) > _MAX_WORDS or set(words) & _OTHER:
        return None

    asked = bool(history) and history[-1]["role"] == "assistant" and history[-1]["content"].endswith(_WHICH)
    looking = bool(set(words) & (_LOOK | {"lists"}))

    # Reading the lists makes the main one, so an unrelated message must not get that far
    pointing = words[0] in ("show", "open", "view", "see", "check") or (words[0] in ("what", "whats") and {"in", "inside"} & set(words))

    if not asked and not (looking and ({"list", "lists", "my", "items", "total", "totals"} & set(words) or pointing)):
        return None

    lists = tracker_lists.all_lists(user_id)
    chosen = _named(words, lists) if looking else None

    if chosen:
        return _contents(user_id, chosen)

    if looking and _asks_for_all(words):
        return _every_list(user_id)

    if not asked:
        return None

    found = _CHOICE.match(text)
    name = found["name"] if found else ""

    if name.isdigit() and 0 < int(name) <= len(lists):
        return _contents(user_id, lists[int(name) - 1])

    chosen = next((entry for entry in lists if _single(entry["name"].casefold()) == _single(name)), None)

    return _contents(user_id, chosen) if chosen else None
