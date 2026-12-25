"""Reading a budget said in chat, by code: no model call.

"my groceries budget is 5000" sets it, "change ... to 6000" changes it,
"remove the groceries budget" clears it, and a question about it shows where
it stands. The list and the amount must be in the user's own words. What is
missing is asked for, once. A number counts only when it stands right next to
the word "budget", so "my budget is too high, I spent 300" sets nothing.
"""

import re
from collections import Counter
from decimal import Decimal, InvalidOperation

import tracker_budget
import tracker_lists
import tracker_newlist
import tracker_numbers
import tracker_rates
import tracker_repo

WHICH_LIST = "Which list is the budget for?"
HOW_MUCH = "How much is the budget for {name}?"
ONLY_SPENDING = "Only spending lists can have a budget."
BAD_AMOUNT = "A budget has to be a number above 0, for example: my groceries budget is 5000."
CANCELLED = "Okay, I did not change the budget."
NO_LIST = 'I found no list with that name. Your lists: {names}. Say one of them, or "cancel".'
NO_BUDGET = "{name} has no budget yet. To set one, say for example: my {lower} budget is 5000."

CONFIRM = 'Do you want the {name} budget to be {money}? Reply "yes" to set it, or "no" to leave it.'
NO_NAMED = 'I found no list called "{name}". Make it first, for example: make a list called {title}, then set its budget.'

_CONFIRM_ASKED = re.compile(r'^Do you want the (?P<name>.+) budget to be (?P<money>.+?)\? Reply "yes"')
_YES_WORDS = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "yes please", "do it", "go ahead", "please do", "confirm"}
# "How do I remove the budget?" asks how; it never removes one
_HOWTO = re.compile(r"^(?:how|where)\s+(?:do|does|can|could|should|would|to|did)\b", re.IGNORECASE)
# "Should my groceries budget be 8000?" asks what to do: it is not an order
_OPINION = re.compile(r"^(?:should|shall|would|will|do you think|is it|what if|how about)\b", re.IGNORECASE)
_MAY_ASK = re.compile(r"^(?:can|could|may)\b", re.IGNORECASE)
# "my groceries budget is abc": a lone word where the number should be
_JUNK = re.compile(r"\bbudgets?\s*(?:is|to|at|be|=|:)\s*(?P<junk>[^\s\d.,?!]+)\s*[.!]?$", re.IGNORECASE)
_OPINION_WORDS = {
    "high", "low", "fine", "ok", "okay", "good", "bad", "small", "big", "tight", "huge", "enough", "over", "gone", "empty",
    "full", "unlimited", "none", "nothing", "tiny", "large", "exhausted", "blown", "broken", "useless", "pointless", "hard",
    "difficult", "easy", "stressful", "important", "fixed", "same", "different", "nonsense", "short", "long", "crazy",
}
_SUBJECT = re.compile(r"\b(?:my|the|our)\s+(?P<name>[\w'-]+(?:\s+[\w'-]+){0,3}?)\s+budgets?\b", re.IGNORECASE)
_FOR_NAME = re.compile(
    r"\bbudgets?\s+(?:for|of|on)\s+(?:(?:the|my)\s+)?(?P<name>[\w'-]+(?:\s+[\w'-]+){0,3}?)\s*(?:\b(?:is|to|at|be)\b|[=:])",
    re.IGNORECASE,
)
_GENERIC = {
    "monthly", "weekly", "yearly", "annual", "daily", "total", "overall", "own", "new", "whole", "current", "spending",
    "general", "this", "that", "it", "here", "these", "those", "a", "an", "my", "our", "month", "week", "year", "main",
}
# Talk about a budget, not an order: "my budget is too high", "I went over budget"
_TALK = re.compile(
    r"\bbudgets?\s+(?:is|was|are|were|has|had|keeps|ran|runs|isn't|isnt|seems|feels|looks|got)\b"
    r"|\b(?:over|under|within|on|off|blew|blown|busted|exceeded|exceeding|broke)\s+(?:my\s+|the\s+|our\s+)?budgets?\b"
    r"|\bmy\s+(?:[\w'-]+\s+){0,3}budgets?\b",
    re.IGNORECASE,
)

_HOW_MUCH_ASKED = re.compile(r"^How much is the budget for (?P<name>.+)\?$")
_CANCEL = {"cancel", "never mind", "nevermind", "forget it", "stop", "no", "nope"}
_UNITS = {
    "rs", "npr", "usd", "inr", "eur", "gbp", "aud", "cad", "jpy", "cny", "aed", "chf", "sgd", "sar", "myr", "thb", "krw",
    "rupee", "rupees", "dollar", "dollars", "euro", "euros", "pound", "pounds", "yen", "yuan", "dirham", "dirhams",
}
UNITS = _UNITS
BAD_RATE = "A rate needs two numbers above 0 and two different units, for example: 1 INR = 1.6 Rs."
MAX_CARDS = 3

_WORD = re.compile(r"\bbudgets?\b", re.IGNORECASE)
_REMOVE = re.compile(r"\b(?:remove|delete|clear|drop|cancel|reset|get rid of|stop)\b.*\bbudgets?\b", re.IGNORECASE)
# A question opens with one of these; "how do I remove the budget?" is never a command
_QUESTION = re.compile(r"^(?:what|what's|whats|how|why|where|when|who|which|is|are|does|do|did|show|check|tell)\b", re.IGNORECASE)
_ENDS_ASKING = re.compile(r"\?\s*$")
_SET_VERB = re.compile(r"\b(?:set|change|make|update|raise|lower|increase|decrease|add|create)\b", re.IGNORECASE)

# A number written with digits, "5000" or "5,000" or "5000.50"; "5k" is not one
_NUM = r"(?<![\w.,])(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?!\w)"
_CUR = r"(?:(?:rs|npr|usd|inr|eur|gbp)\.?\s*|[$€£]\s*)?"
# Between the words only spaces, ":", "=" and "," may stand: a "-" belongs to the number ("to -5" is negative)
_GAP = r"[\s:=,]+"
_FILLER = r"(?:(?:is|to|of|at|be|are|will|now|for|as|set|equals?)" + _GAP + r"){0,3}"
# "budget for groceries is 5000", "budget for the trip 2026 to 5000": words may stand before the verb
_NAMED = r"(?:(?:for|of|on|in)\s+(?:(?:the|my)\s+)?(?:[\w'-]+\s+){0,4}?(?:is|to|at|be|=|:)" + _GAP + r")?"
_AFTER = re.compile(r"\bbudgets?" + _GAP + _NAMED + _FILLER + _CUR + _NUM + r"(?:\s*([a-z]{1,8})\b)?", re.IGNORECASE)
_BEFORE = re.compile(_NUM + r"(?:\s*([a-z]{1,8})\b)?\s+budgets?\b", re.IGNORECASE)
_ANSWER = re.compile(
    r"^[^\w-]*(?:(?:it'?s|its|about|around|just|make it)[^\w-]*)?" + _CUR + _NUM + r"(?:\s*([a-z]{1,8}))?\W*$", re.IGNORECASE,
)


# "1 INR = 1.6 Rs", "100 usd is 13000 rs", "rate: inr = 1.6 rs" (the first amount may be left out: it is 1)
_RATE = re.compile(
    r"^[^\w-]*(?:(?:the\s+)?(?:exchange\s+)?rate\s*(?:is|=|:)?\s*)?"
    r"(?:" + _NUM + r"\s*)?([a-z]{1,12})\s*(?:==|=|is|equals?|are|->|→)\s*" + _NUM + r"\s*([a-z]{1,12})\W*$",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    return " ".join(str(text or "").split())


def read_number_answer(text: str) -> tuple[Decimal | None, str | None]:
    """An amount typed as a bare answer ("60", "60 Rs", "it's 60"): (the
    amount, the currency word said). (None, None) when it is not one."""

    return _read_amount(_ANSWER.match(_plain_numbers(_clean(text))))


def concerns(message: str, history: list[dict]) -> bool:
    """Whether this message may be about a budget: it says "budget", it looks
    like a rate, or it answers one of our budget questions. No database, so it
    is cheap."""

    # "make a list called X: ..., no budget" makes a list; it never sets a budget
    if tracker_newlist.read_request(message or "") is not None:
        return False

    if _WORD.search(message or "") or _RATE.match(_clean(message)):
        return True

    last = history[-1] if history and history[-1]["role"] == "assistant" else None

    return bool(
        last and (last["content"] == WHICH_LIST or _HOW_MUCH_ASKED.match(last["content"]) or _CONFIRM_ASKED.match(last["content"]))
    )


def _plain_numbers(text: str) -> str:
    """One way to write a number: "20k" -> "20000", "2 lakh" -> "200000", "five thousand" -> "5000"."""

    out, last = [], 0

    for value, start, end in tracker_numbers.spans(text.lower()):
        out.append(text[last:start])
        out.append(format(value, "f"))
        last = end

    out.append(text[last:])

    return "".join(out)


def _single(name: str) -> str:
    """"groceries" and "grocery", "expense" and "expenses" are one name."""

    name = name.casefold()

    return re.sub(r"(?:ies|y)$", "i", name) if name.endswith(("ies", "y")) else name.removesuffix("s")


def _find(user_id: str, text: str) -> tuple[dict | None, str | None]:
    """(the list the text names, the words that named it). A whole name first;
    else a singular or plural of it ("budget for expense" is the list Expenses)."""

    found = tracker_lists.find_in_text(user_id, text)

    if found:
        return found, found["name"]

    words = re.findall(r"[\w'-]+", text)

    for entry in sorted(tracker_lists.existing(user_id), key=lambda item: -len(item["name"])):
        size = len(entry["name"].split())

        for start in range(len(words) - size + 1):
            phrase = " ".join(words[start:start + size])

            if _single(phrase) == _single(entry["name"]):
                return entry, phrase

    return None, None


def _read_amount(match) -> tuple[Decimal | None, str | None]:
    """(the amount, the unit said). A negative or impossible number is
    Decimal(0), which the budget then refuses."""

    if match is None:
        return None, None

    try:
        amount = Decimal(match.group(1).replace(",", ""))
    except InvalidOperation:
        amount = Decimal(0)

    said = (match.group(2) or "").strip()

    return amount, (said if said.casefold() in _UNITS else None)


def _read(text: str, list_name: str | None) -> dict:
    """What the message says. The list's name is taken out first, so a number in
    a name ("Trip 2026") is never read as the budget."""

    clean = _clean(re.sub(re.escape(list_name), " ", text, flags=re.IGNORECASE) if list_name else text)
    clean = _plain_numbers(clean)
    amount, unit = _read_amount(_AFTER.search(clean) or _BEFORE.search(clean))

    remove, verb = bool(_REMOVE.search(clean)), bool(_SET_VERB.search(clean))
    command = remove or verb or amount is not None

    return {
        "remove": remove,
        "verb": verb,
        # "can you set it to 5000?" is a request; "groceries budget?" and "how much is left?" are questions
        "asks": bool(_QUESTION.match(clean)) or (bool(_ENDS_ASKING.search(clean)) and not command),
        "short": len(clean.split()) <= 4,
        "amount": amount,
        "unit": unit,
    }


def _records_unit(user_id: str, list_id: str) -> str:
    """The unit most of the list's records use, "" when there is none."""

    items = tracker_repo.list_records(
        user_id, None, None, None, tracker_repo.MAX_RECORDS_PER_USER, list_id=list_id,
    )["items"]
    units = Counter(item["unit"] for item in items if item["unit"])

    return units.most_common(1)[0][0] if units else ""


def _say(text: str, list_ids: list[str] | None = None) -> dict:
    return {"text": text, "list_ids": list_ids or []}


def _set(user_id: str, found: dict, amount: Decimal, said_unit: str | None) -> dict:
    if found["kind"] != "spending":
        return _say(ONLY_SPENDING)

    unit = said_unit or found["budget_unit"] or _records_unit(user_id, found["id"])

    if tracker_budget.set_budget(user_id, found["id"], amount, unit) is None:
        return _say(BAD_AMOUNT)

    what = "changed to" if found["budget"] else "set to"

    return _say(f"{found['name']} budget {what} {tracker_budget.money(amount, unit)}.", [found["id"]])


def _clear(user_id: str, found: dict) -> dict:
    if not found["budget"]:
        return _say(f"{found['name']} has no budget.")

    tracker_budget.clear_budget(user_id, found["id"])

    return _say(f"Removed the {found['name']} budget.")


def _show(user_id: str, found: dict) -> dict:
    card = tracker_budget.status(user_id, found["id"])

    if card is None:
        return _say(NO_BUDGET.format(name=found["name"], lower=found["name"].casefold()))

    return _say(tracker_budget.sentence(card), [found["id"]])


def _acted(user_id: str, found: dict, read: dict) -> dict:
    """Do what a message, with its list found, asks for."""

    if read["remove"]:
        return _clear(user_id, found)

    if read["amount"] is not None:
        return _set(user_id, found, read["amount"], read["unit"])

    return _say(HOW_MUCH.format(name=found["name"]))


def _howto(found: dict | None, read: dict) -> dict:
    name = (found["name"] if found else "groceries").casefold()
    remove = f"To remove it, say: remove the {name} budget."

    return _say(remove if read["remove"] else f"To set or change it, say for example: my {name} budget is 5000. {remove}")


def _named(text: str) -> str | None:
    """The list name a message gives ("my food budget is 300"), None when it says only
    "my budget" or a word like "monthly" or "this" that is not the name of a list."""

    found = _FOR_NAME.search(text) or _SUBJECT.search(text)

    if not found:
        return None

    name = found["name"].strip()

    return None if any(word.casefold() in _GENERIC for word in name.split()) else name


def _which(text: str) -> dict:
    name = _named(text)

    return _say(NO_NAMED.format(name=name, title=name[:1].upper() + name[1:]) if name else WHICH_LIST)


def only_talks(message: str) -> bool:
    """A message that speaks about a budget without ordering anything ("my budget
    is too high, I spent 300 on lunch"): it stays ordinary chat, not an expense."""

    return bool(_WORD.search(message or "") and _TALK.search(message or ""))


def is_command(user_id: str, message: str, history: list[dict]) -> bool:
    """Whether this message, said with documents chosen, orders a budget change (or
    answers one of our budget questions), so it is not a question about the documents."""

    last = history[-1] if history and history[-1]["role"] == "assistant" else None

    if last and (last["content"] == WHICH_LIST or _HOW_MUCH_ASKED.match(last["content"]) or _CONFIRM_ASKED.match(last["content"])):
        return True

    text = _clean(message)

    if not _WORD.search(text):
        return False

    found, typed = _find(user_id, text)
    read = _read(text, typed)

    return not read["asks"] and (found is not None or "?" not in text) and (
        read["amount"] is not None or read["remove"] or read["verb"]
    )


def _fresh(user_id: str, message: str) -> dict | None:
    text = _clean(message)

    if not _WORD.search(text):
        return None

    # "My food court budget is 800. My food budget is 300.": each sentence is its own budget
    parts = [part for part in re.split(r"(?<!\brs\.)(?<=[.!;])\s+", text, flags=re.IGNORECASE) if _WORD.search(part)]

    if len(parts) > 1:
        answers = [answer for answer in (_fresh_one(user_id, part) for part in parts) if answer]
        ids = list(dict.fromkeys(i for answer in answers for i in answer["list_ids"]))

        return _say(" ".join(answer["text"] for answer in answers), ids[:MAX_CARDS]) if answers else None

    return _fresh_one(user_id, text)


def _fresh_one(user_id: str, text: str) -> dict | None:
    found, typed = _find(user_id, text)
    read = _read(text, typed)

    # "How do I remove my groceries budget?" is told how, and nothing is removed
    if read["asks"] and _HOWTO.match(text):
        return _howto(found, read)

    # "Should my groceries budget be 8000?" asks first; it changes nothing yet
    if found and read["amount"] is not None and not read["remove"] and (
        _OPINION.match(text) or (_MAY_ASK.match(text) and not read["verb"])
    ):
        if found["kind"] != "spending":
            return _say(ONLY_SPENDING)

        if read["amount"] <= 0:
            return _say(BAD_AMOUNT)

        return _say(CONFIRM.format(name=found["name"], money=tracker_budget.money(read["amount"], read["unit"] or found["budget_unit"] or "")))

    # A question about a budget shows it; it never sets or removes one
    if read["asks"]:
        return _show(user_id, found) if found else None

    # "my groceries budget is abc": not a number, so nothing is set
    junk = _JUNK.search(_plain_numbers(text))

    if junk and read["amount"] is None and not read["remove"]:
        return None if junk["junk"].casefold() in _OPINION_WORDS else _say(BAD_AMOUNT)

    if found is None:
        # "my budget is 5000" or "set a budget": say which list it is for
        if read["remove"] or read["amount"] is not None or read["verb"]:
            return _which(text)

        return None

    # "groceries budget", "set the groceries budget": the amount is what is missing
    if read["remove"] or read["amount"] is not None or read["verb"] or read["short"]:
        return _acted(user_id, found, read)

    return None


def _number(text: str | None) -> Decimal:
    try:
        return Decimal((text or "1").replace(",", ""))
    except InvalidOperation:
        return Decimal(0)


def _rate(user_id: str, message: str) -> dict | None:
    """"1 INR = 1.6 Rs": save the rate and show the budgets it affects. None
    unless both units are real units (in use, or a known currency word) and at
    least one is in use, so "1 lunch is 300 rs" and "2 kg is 4 lb" save nothing."""

    found = _RATE.match(_clean(message))

    if found is None:
        return None

    amount_a, unit_a, amount_b, unit_b = _number(found.group(1)), found.group(2), _number(found.group(3)), found.group(4)
    a, b = tracker_rates.key(unit_a), tracker_rates.key(unit_b)
    used = tracker_rates.units_in_use(user_id)

    if not ({a, b} & used) or any(unit not in used and unit not in _UNITS for unit in (a, b)):
        return None

    if not tracker_rates.set_rate(user_id, amount_a, unit_a, amount_b, unit_b):
        return _say(BAD_RATE)

    text = f"Saved: {tracker_budget.money(amount_a, unit_a)} = {tracker_budget.money(amount_b, unit_b)}."
    shown = []

    for entry in tracker_lists.existing(user_id):
        if entry["budget"] and tracker_rates.key(entry["budget_unit"]) in {a, b} and len(shown) < MAX_CARDS:
            card = tracker_budget.status(user_id, entry["id"])

            if card is not None:
                shown.append(card)
                text += " " + tracker_budget.sentence(card)

    return _say(text, [card["list_id"] for card in shown])


def _after_which_list(user_id: str, answer: str, earlier: str) -> dict | None:
    """The user named a list; the earlier message said what to do with it."""

    if _clean(answer).casefold().strip(" .!") in _CANCEL:
        return _say(CANCELLED)

    found, _typed = _find(user_id, _clean(answer))

    if found is None:
        # A short answer that names no list is not left to the model, which would
        # say it changed the budget: say which lists there are
        if len(answer.split()) <= 4 and "?" not in answer and not tracker_newlist.is_talk(answer):
            names = ", ".join(entry["name"] for entry in tracker_lists.existing(user_id)[:10])

            return _say(NO_LIST.format(names=names))

        return None

    return _acted(user_id, found, _read(_clean(earlier), None))


def _after_how_much(user_id: str, answer: str, name: str) -> dict | None:
    text = _clean(answer)

    if text.casefold().strip(" .!") in _CANCEL:
        return _say(CANCELLED)

    amount, unit = _read_amount(_ANSWER.match(_plain_numbers(text)))
    found = tracker_lists.find_in_text(user_id, name)

    if amount is None or found is None:
        return None

    return _set(user_id, found, amount, unit)


def reply(user_id: str, message: str, history: list[dict]) -> dict | None:
    """{"text", "list_ids"} when this message is about a budget (list_ids: the
    lists to show a card for), else None. May set, change or remove a budget.
    `history` is the last messages before this one, oldest first."""

    last = history[-1] if history and history[-1]["role"] == "assistant" else None
    confirm = _CONFIRM_ASKED.match(last["content"]) if last else None

    if confirm:
        answer = _clean(message).casefold().strip(" .!")

        if answer in _CANCEL:
            return _say(CANCELLED)

        found = tracker_lists.find_in_text(user_id, confirm["name"])
        amount, unit = _read_amount(_ANSWER.match(_plain_numbers(confirm["money"])))

        if answer in _YES_WORDS and found and amount is not None:
            return _set(user_id, found, amount, unit)

    if last and last["content"] == WHICH_LIST and len(history) > 1:
        answered = _after_which_list(user_id, message, history[-2]["content"])

        if answered:
            return answered

    asked = _HOW_MUCH_ASKED.match(last["content"]) if last else None

    if asked:
        answered = _after_how_much(user_id, message, asked["name"])

        if answered:
            return answered

    return _rate(user_id, message) or _fresh(user_id, message)
