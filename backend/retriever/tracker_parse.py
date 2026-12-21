"""Reading number records from a user's message, by code.

The model only copies words out of the message (see llm.extract_records).
Nothing it returns is used unless it is also in the user's own words: an
amount must be a number the message contains (in digits or words), a category and a unit must
appear in the message, and a day comes only from date words the message
contains. A value that fails these counts as missing, and the user is asked.
Every reply sentence here is fixed text; none repeats what the model wrote.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

import journal_dates
import tracker_numbers
import tracker_view
import tracker_workout

MAX_RECORDS_PER_MESSAGE = 20  # the most a card can hold (the approval takes 20 decisions)
MAX_LIST_CHARS = 1500
MAX_LIST_LINES = 30
MAX_AMOUNT = Decimal("1000000000")
MAX_CATEGORY_CHARS = 40
MAX_UNIT_CHARS = 20
MAX_MESSAGE_CHARS = 200
ALL_TIME_FROM = date(2000, 1, 1)
NO_UNIT = "-"  # in a card decision: the user cleared the unit (empty means "as proposed")

_QUESTION_START = re.compile(
    r"^(?:(?:please|hey|so|and|can you|could you) )*"
    r"(?:what|when|which|why|where|who|how|did|do|does|have|has|is|are|was|were"
    r"|show|list|summari[sz]e|tell me|give me|find)\b"
)
_TOTAL_START = re.compile(
    r"^(?:(?:please|hey|so|and|can you|could you) )*"
    r"(?:how (?:much|many|far|long)|what(?:'s| is| was| were)? (?:my |the )?(?:total|sum)"
    r"|(?:give|show|tell) (?:me )?(?:the |a |my )?(?:total|sum)|total|sum)\b"
)
# The new number must follow the trigger words directly ("sorry, it was 350"),
# so "it was a lovely run of 5 km" stays an ordinary message
_CORRECTION = re.compile(
    r"^(?:sorry|oops|actually|my bad|i meant|i mean|make (?:that|it)|correction"
    r"|it was|that was|it should be|that should be|should be|change (?:that|it) to)\b"
    r"[\s,:-]*(?:(?:it|that) (?:was|is|should be)|i meant|i mean|make (?:that|it)|should be|to)?"
    r"[\s,:-]*(?:rs\.?|inr|usd)?\s*[₹$€£]?\s*\d"
)
_PLAIN_AMOUNT = re.compile(r"^\d{1,10}(?:\.\d{1,2})?$")
_CURRENCY = re.compile(r"[₹$€£\s]|^(?:rs\.?|inr|usd|eur|gbp)|(?:rs\.?|inr|usd|eur|gbp|rupees)$", re.IGNORECASE)
_STUCK_UNIT_ANY = re.compile(r"\d(?:rs|inr|usd|rupees)$|^(?:rs|inr)\.?\d", re.IGNORECASE)
# The currency written against a number: "150rs", "rs.150"
_STUCK_UNIT = r"(?<!\w)(?:(rs|inr)\.? ?{n}(?![\d.])|{n} ?(rs|inr|usd|rupees)(?!\w))"


def _squash(text: str) -> str:
    return " ".join((text or "").lower().split())


def is_question(message: str) -> bool:
    """A question to the chat ("what is 5 km in miles"), not an answer to ours."""

    text = _squash(message)

    return text.endswith("?") or _QUESTION_START.match(text) is not None


def looks_like_list(message: str) -> bool:
    """Several lines, most of them with a number: a list of things to log
    ("coffee 50" / "lunch 200"). A question, or text with one number in it
    (an address), is not a list."""

    text = (message or "").strip()
    lines = [line for line in text.splitlines() if line.strip()]

    if not 2 <= len(lines) <= MAX_LIST_LINES or len(text) > MAX_LIST_CHARS:
        return False

    if text.endswith("?") or is_question(lines[0]):
        return False

    numbered = [line for line in lines if re.search(r"[0-9]", line)]

    return len(numbered) >= 2 and len(numbered) * 2 >= len(lines)


def could_be_short_log(message: str) -> bool:
    """A short statement, not a question: the only kind worth a look for a workout list's name."""

    text = _squash(message)

    return 0 < len(text) <= MAX_MESSAGE_CHARS and not text.endswith("?")


# A number written in words counts only next to one of these ("I have two cats" does not)
_LOG_CUE = re.compile(
    r"\b(?:spent|spend|paid|bought|cost|costs|earned|gave|ran|walked|jogged|cycled|swam|rode|lifted"
    r"|rs|inr|rupees|usd|dollars|km|minutes|mins|hours|pages|sets|reps|kg)\b"
)


def looks_like_log(message: str) -> bool:
    """A short statement with a number in it: digits, or a number in words
    next to a word about spending or activity. Questions and long text never
    reach the model."""

    text = _squash(message)

    if not text or len(text) > MAX_MESSAGE_CHARS or text.endswith("?"):
        return False

    spoken = tracker_numbers.spans(text)

    if not re.search(r"\d", text) and not (spoken and _LOG_CUE.search(text)):
        return False

    # "did three sets" is a statement, though "did" usually starts a question
    if text.startswith("did ") and any(start == 4 for _, start, _ in spoken):
        return True

    return not _QUESTION_START.match(text)


_TOTAL_TOPIC = re.compile(
    r"\b(?:spen[dt]|spending|paid|pay|cost|costs|earn(?:ed)?|ran|run|running|walk(?:ed)?|read|reading"
    r"|log(?:ged)?|work(?:ed)?|train(?:ed|ing)?|exercis\w*|cycl\w*|swam|swim\w*|total|sum)\b"
)
# "give me the total of groceries": a total asked for in words, with no sum of numbers in it
_GIVE_TOTAL = re.compile(r"^(?:(?:please|hey|so|and|can you|could you) )*(?:give|show|tell)(?: me)? (?:the |a |my )?total\b")
_ABOUT_ME = re.compile(r"\b(?:i|my|i've|ive|we|our|them|those|these|both)\b")


def asks_for_total(message: str) -> bool:
    """"how much did I spend...", "total km this month": a total question about
    the user's own spending or activity. "how much?" and "how many days are in a
    leap year" are ordinary questions and are left to the chat."""

    text = _squash(re.sub(r"[^\w\s'-]", " ", message or ""))

    if not 0 < len(text) <= MAX_MESSAGE_CHARS:
        return False

    # "show my total listwise", "in which list how much did I spend": a total split by list or item
    if tracker_view.asks(text):
        return True

    if not _TOTAL_START.match(text):
        return False

    return _TOTAL_TOPIC.search(text) is not None and (
        _ABOUT_ME.search(text) is not None or text.startswith(("total", "sum"))
        or (_GIVE_TOTAL.match(text) is not None and not any(char.isdigit() for char in text))
    )


def is_correction(message: str) -> bool:
    """"sorry, it was 350", "actually 350", "make that 350"."""

    text = _squash(re.sub(r"[^\w\s.'₹$€£-]", " ", message or ""))

    # "actually fifty" reads as "actually 50"; small words ("one of those days") stay
    for value, start, end in reversed(tracker_numbers.spans(text)):
        if value >= 10:
            text = f"{text[:start]}{value:f}{text[end:]}"

    return len(text) <= 60 and _CORRECTION.match(text) is not None


# ---------- Values ----------

def _parse_amount(text: str, allow_zero: bool = False) -> Decimal | None:
    """A plain positive number with up to two decimals, or None (zero too, when allowed)."""

    plain = _CURRENCY.sub("", str(text or "")).replace(",", "")

    if not _PLAIN_AMOUNT.match(plain):
        return None

    try:
        amount = Decimal(plain)
    except InvalidOperation:
        return None

    return amount if (0 <= amount if allow_zero else 0 < amount) and amount <= MAX_AMOUNT else None


def check_amount(text: str, allow_zero: bool = False) -> Decimal | None:
    """An amount typed on a card or form: a plain positive number, else None.
    A checklist item's price may be 0 (not priced yet): the caller says so."""

    return _parse_amount(text, allow_zero)


def clean_category(text: str) -> str:
    return _tidy(text, MAX_CATEGORY_CHARS)


def clean_unit(text: str) -> str:
    return _tidy(text, MAX_UNIT_CHARS)


def numbers_in(message: str) -> set[Decimal]:
    return {value for value, _, _ in tracker_numbers.spans(message) if value <= MAX_AMOUNT}


def _tidy(text: str, limit: int) -> str:
    return _squash(str(text or "").strip().lstrip("#"))[:limit]


def _written_amount(item: dict, message: str) -> str:
    """The amount the model copied, if it is a number in the user's message:
    as written when it is plain ("Rs 450"), else in digits ("1.2k" is "1200")."""

    copied = str(item.get("amount") or "").strip()
    amount = _parse_amount(copied)

    # "150rs" is saved as the number alone; "Rs 450" stays as written
    if amount is not None and _STUCK_UNIT_ANY.search(copied):
        copied = _CURRENCY.sub("", copied)

    if amount is None:
        said = set() if copied.startswith("-") else numbers_in(copied)

        if len(said) != 1:
            return ""

        copied = format(said.pop().normalize(), "f")
        amount = _parse_amount(copied)

    return copied if amount is not None and amount in numbers_in(message) else ""


def ground(
    items: list[dict], message: str, today: date, need_unit: bool = False, workout: bool = False,
) -> tuple[list[dict], list[dict]]:
    """(complete records, what the first incomplete item lacks).

    Each record: {"amount": Decimal, "unit", "category", "date": date,
    "date_assumed": bool}. `missing` is [] or one {"field": "amount" |
    "category" | "unit", "amount": the amount as the user wrote it, or "",
    "count": how many items lack a unit (unit only)}. With need_unit, a record
    whose unit the user did not write is asked about, not saved without one;
    any missing category or amount is asked about first. For a workout list an
    amount is optional when the message gives sets, reps, weight or minutes
    (record["detail"], each only if the user wrote that number); with neither,
    {"field": "detail", "category"} is asked about."""

    text = _squash(message)
    records: list[dict] = []
    missing: list[dict] = []
    units_missing: list[str] = []

    for raw in (items or [])[:MAX_RECORDS_PER_MESSAGE]:
        if not isinstance(raw, dict):
            continue

        written = _written_amount(raw, message)
        category = _tidy(raw.get("category"), MAX_CATEGORY_CHARS)
        unit = _tidy(raw.get("unit"), MAX_UNIT_CHARS)
        detail = tracker_workout.grounded(raw, message) if workout else {}

        if workout:
            if not category or category not in text:
                if not missing:
                    missing.append({"field": "category", "amount": written})
                continue

            if not written and not detail:
                if not missing:
                    missing.append({"field": "detail", "amount": "", "category": category})
                continue
        elif not written or not category or category not in text:
            if not missing:
                missing.append({"field": "amount" if not written else "category", "amount": written})
            continue

        unit = unit if unit and unit in text else ""

        if not unit and written:
            plain = re.escape(_CURRENCY.sub("", written))
            stuck = re.search(_STUCK_UNIT.format(n=plain), text)
            unit = (stuck[1] or stuck[2]) if stuck else ""

        if need_unit and not unit and written:
            units_missing.append(written)
            continue

        words = _squash(raw.get("date_words"))
        day = journal_dates.resolve(words, today) if words and words in text else None

        record = {
            "amount": _parse_amount(written) if written else Decimal(0),
            "unit": unit if written else "",
            "category": category,
            "date": day or today,
            "date_assumed": day is None,
        }

        if detail:
            record["detail"] = detail

        records.append(record)

    if not missing and units_missing:
        missing.append({"field": "unit", "amount": units_missing[0], "count": len(units_missing)})

    return records, missing


def ground_correction(item: dict, message: str, today: date) -> dict:
    """The fields a correction states ({"amount": Decimal, "unit", "category",
    "date"}), each only if it is in the user's own words. The rest of the
    record stays as it was."""

    text = _squash(message)
    changes: dict = {}

    if _written_amount(item, message):
        changes["amount"] = _parse_amount(_written_amount(item, message))

    category = _tidy(item.get("category"), MAX_CATEGORY_CHARS)
    unit = _tidy(item.get("unit"), MAX_UNIT_CHARS)
    words = _squash(item.get("date_words"))
    day = journal_dates.resolve(words, today) if words and words in text else None

    if category and category in text:
        changes["category"] = category

    if unit and unit in text:
        changes["unit"] = unit

    if day:
        changes["date"] = day

    return changes


# ---------- Questions about totals ----------

_ALL_OF_IT = frozenset({
    "spending", "spendings", "expense", "expenses", "money", "everything", "all", "all of it", "it all", "my spending",
    "total", "totals", "my total", "my totals", "cost", "costs", "my expenses", "my money", "the total", "stuff",
})


def read_query(
    message: str, today: date, known_categories: list[str], known_units: list[str] | None = None,
) -> dict | None:
    """{"from", "to", "category", "unit", "label"} for "how much did I spend on
    food this week?", else None. No period named means all time."""

    text = _squash(re.sub(r"[^\w\s'-]", " ", message or ""))

    if not asks_for_total(message):
        return None

    days = journal_dates.period_in(text, today)
    label = journal_dates.period_words(text) if days else ""
    rest = text.replace(label, " ") if label else text
    rest = tracker_view.strip(rest)  # "total of groceries item wise": the view words are not a category

    category = next(
        (c for c in sorted(known_categories, key=len, reverse=True) if re.search(rf"\b{re.escape(c)}\b", rest)),
        None,
    )

    if category is None and (named := re.search(r"\b(?:on|for|of)\s+(?:my |the |a )?([a-z][a-z -]{0,38})$", rest.strip())):
        category = _tidy(named.group(1), MAX_CATEGORY_CHARS) or None

    # "a table of my spending", "total of everything": a word for all of it, not the name of a category
    if category and category.casefold() in _ALL_OF_IT and category.casefold() not in {c.casefold() for c in known_categories}:
        category = None

    unit = next(
        (u for u in sorted(known_units or [], key=len, reverse=True) if re.search(rf"\b{re.escape(u)}\b", rest)),
        None,
    )

    return {
        "from": days[0] if days else ALL_TIME_FROM,
        "to": days[1] if days else today,
        "category": category,
        "unit": unit,
        "label": label or "all time",
    }


# ---------- Fixed reply text ----------

def _number(value: Decimal) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _count(count: int) -> str:
    return "1 record" if count == 1 else f"{count} records"


def question_for(entry: dict) -> str:
    """One short question about what is missing."""

    if entry.get("field") == "category":
        return f"What was the {entry['amount']} for?" if entry.get("amount") else "What was that for?"

    if entry.get("field") == "unit":
        many = entry.get("count", 1)

        if many >= 2:
            return f'What unit are the {many} amounts without one in? (for example inr, km or pages, or say "no unit")'

        return f'What unit is the {entry["amount"]} in? (for example inr, km or pages, or say "no unit")'

    if entry.get("field") == "detail":
        return f'What did you do for the {entry.get("category", "workout")}? (for example 3 sets of 10, 40 kg or 25 min)'

    return "How much was it?"


# The whole message says only that they exercised: anything more is ordinary talk
_WORKOUT_VISIT = re.compile(
    r"^(?:(?:hey|so|and) )?(?:i )?(?:just )?"
    r"(?:(?:went to|hit|was at|got back from|came back from|am back from) (?:the )?gym"
    r"|worked out|did (?:a |my )?workout|exercised)"
    r"(?: (?:today|yesterday|this (?:morning|evening|afternoon)|tonight|just now))?[.!]*$"
)
_DECLINE = re.compile(r"^(?:no|nope|not now|no thanks|no thank you|skip|later|nothing)[.!]*$")
_OFFER = re.compile(
    r"(?:Log a workout in|What would you like to add to) (.{1,40})[?] Tell me [^()]*[(]for example [^()]*[)][.]$"
)


def item_question(name: str) -> str:
    return f"What would you like to add to {name}? Tell me the item, with its price if you know it (for example rice 1400 rs)."


def is_workout_visit(message: str) -> bool:
    return _WORKOUT_VISIT.match(_squash(message)) is not None


def declines(answer: str) -> bool:
    return _DECLINE.match(_squash(answer)) is not None


def workout_offer(name: str) -> str:
    return f"Log a workout in {name}? Tell me what you did (for example bench press 3x10 at 40 kg)."


def offered_list(reply: str) -> str:
    """The list our offer at the end of an answer named, or ""."""

    found = _OFFER.search((reply or "").strip())

    return found.group(1) if found else ""


_EXERCISE = re.compile(
    r"^(?:i )?(?:just )?(?:did |done |completed )?(?:(\d{1,3}) ?(?:sets? of|x) ?)?(\d{1,4}) "
    r"(push[- ]?ups?|pull[- ]?ups?|sit[- ]?ups?|chin[- ]?ups?|squats?|lunges?|burpees?|crunches|jumping jacks?"
    r"|bench[- ]?press(?:es)?|dead[- ]?lifts?|shoulder press(?:es)?|leg press(?:es)?|(?:bicep )?curls?|dips)"
    r"(?: (today|yesterday)| this (?:morning|evening|afternoon))?(?: (?:in|to) [\w ]{1,40})?[.!]*$"
)


def exercise_item(message: str) -> dict | None:
    """"i did 30 pushups" read by code, in the shape the model would copy it."""

    text = _squash(message)

    for value, start, end in reversed(tracker_numbers.spans(text)):
        text = f"{text[:start]}{value:f}{text[end:]}"

    found = _EXERCISE.match(text)

    if not found:
        return _gym_item(text)

    sets, reps, name, day = found.groups()

    return {"amount": "", "unit": "", "category": name, "date_words": day or "", "sets": sets, "reps": reps}


_GYM_NAMES = re.compile(
    r"(?:(?:incline|decline|flat|dumbbell|barbell|romanian|front|back|hammer) )?"
    r"(?:push[- ]?ups?|pull[- ]?ups?|sit[- ]?ups?|chin[- ]?ups?|squats?|lunges?|burpees?|crunches|dips|planks?"
    r"|bench(?:[- ]?press(?:es)?)?|dead[- ]?lifts?|(?:shoulder|chest|leg|overhead) press(?:es)?|(?:bicep |leg )?curls?"
    r"|leg extensions?|lat pull[- ]?downs?|(?:barbell )?rows?|treadmill|cycling|elliptical|running|jogging)"
)
# The parts a gym message is made of, in any order
_GYM_PARTS = (
    ("sets_reps", re.compile(r"\b([1-9]|1\d|20) ?[x×*] ?(\d{1,4})\b(?! ?(?:kg|lb))")),
    ("sets", re.compile(r"\b(\d{1,3}) ?sets?(?: of)?\b")),
    ("reps", re.compile(r"\b(\d{1,4}) ?reps?(?: of)?\b")),
    ("weight", re.compile(r"(?:(?:at|with)\b ?|@ ?)?\b(\d{1,4}(?:\.\d{1,2})?) ?(kgs?|lbs?)\b")),
    ("minutes", re.compile(r"(?:\b(?:for|in) )?\b(\d{1,4}) ?(?:min|mins|minutes)\b")),
)


def _gym_item(text: str) -> dict | None:
    """"bench 40kg 3x12": the numbers taken out, only an exercise's name may be left."""

    item = {"amount": "", "unit": "", "date_words": ""}

    for field, pattern in _GYM_PARTS:
        found = pattern.search(text)

        if not found:
            continue

        if field == "sets_reps":
            item["sets"], item["reps"] = found.groups()
        elif field == "weight":
            item["weight"], item["weight_unit"] = found.groups()
        else:
            item[field] = found[1]

        text = f"{text[:found.start()]} {text[found.end():]}"

    if len(item) == 3:  # no number belonged to an exercise
        return None

    if day := re.search(r"\b(today|yesterday)\b", text):
        item["date_words"] = day[1]
        text = text.replace(day[1], " ")

    name = " ".join(re.sub(r"[,.!:-]+(?= |$)", " ", text).split())
    name = re.sub(r"^(?:i )?(?:just )?(?:did |done |completed )?|^(?:of|on) | (?:of|for|on)$", "", name)

    return {**item, "category": name} if _GYM_NAMES.fullmatch(name) else None


_AND_JOURNAL = re.compile(
    r"^(?P<first>.+?)[,.;]?\s+(?:and|also|then)(?:\s+also)?\s+(?:please\s+)?(?:save|add|write|note|make|create|put|log)\b"
    r"[^,.;]{0,20}?\b(?:journal|diary)(?:\s+entry)?(?:\s+(?:that|about|saying))?(?:\s+how)?[\s:,-]+(?P<entry>.+)$",
    re.IGNORECASE | re.DOTALL,
)


def split_journal(message: str) -> tuple[str, str]:
    """"spent 250 on momo and write in my journal that ...": (the rest, the
    entry), or (the message, "")."""

    found = _AND_JOURNAL.match((message or "").strip())

    return (found["first"], found["entry"].strip()) if found else (message, "")


_JOIN = r"[,.;]?\s+(?:and|also|then)(?:\s+(?:also|then))?\s+"
_DELETE_LAST = re.compile(r"^(?P<rest>.+?)" + _JOIN + r"(?P<delete>(?:please\s+)?(?:delete|remove|erase)\b.+)$", re.IGNORECASE)
_DELETE_FIRST = re.compile(
    r"^(?P<delete>(?:please\s+)?(?:delete|remove|erase)\b.+?)" + _JOIN
    + r"(?P<rest>(?:add|log|save|put|spent|paid|bought)\b.+)$", re.IGNORECASE,
)
# A request that can be answered at once: a total, showing a list, ticking off
_SIDE = (
    r"(?:(?:please|can you|could you)\s+)?(?:(?:tell me|let me know)\b|show\s+(?:me\b|my\b)"
    r"|how\s+(?:much|many)\b|what(?:'s|\s+is)\s+my\s+total\b|tick\b|mark\b|check\s+off\b)"
)
_SIDE_LAST = re.compile(r"^(?P<rest>.+?)" + _JOIN + r"(?P<side>" + _SIDE + r".*)$", re.IGNORECASE)
_SIDE_FIRST = re.compile(
    r"^(?P<side>" + _SIDE + r".+?)" + _JOIN + r"(?P<rest>(?:add|log|save|put|spent|paid|bought)\b.+)$", re.IGNORECASE,
)


def split_side(message: str) -> tuple[str, str]:
    """"add 600 for candles and tell me how much I spent": (the rest, the other
    request), or (the message, "")."""

    text = (message or "").strip()
    found = _SIDE_FIRST.match(text) or _SIDE_LAST.match(text)

    if not found:
        return message, ""

    side = re.sub(r"^(?:(?:please|can you|could you)\s+)?(?:tell me|let me know|show me)\s+(?=how|what|total)", "",
                  found["side"], flags=re.IGNORECASE)

    return found["rest"], side


# What follows one of our questions once the rest of the message is dealt with
_AFTER_DELETE = re.compile(
    r"\n\n(?:Deleted |Okay, nothing was deleted|That changed |I found no |Your totals for |No records found for )[\s\S]*$"
)


def split_delete(message: str) -> tuple[str, str]:
    """"add 250 lunch and delete my last expense": (the rest, the deletion),
    or (the message, "")."""

    text = (message or "").strip()
    found = _DELETE_FIRST.match(text) or _DELETE_LAST.match(text)

    return (found["rest"], found["delete"]) if found else (message, "")


_CLAUSES = re.compile(r"[,;\n]|\b(?:and|then|also)\b")


def split_exercises(message: str) -> tuple[list[str], str]:
    """(the parts that are exercises, the rest) of a message that says several
    things: "400rs on petrol and did 50 benchpress"."""

    parts = [part.strip() for part in _CLAUSES.split(message) if part.strip()]

    # "deadlift 80kg, 3x5" is one exercise, not two things
    if len(parts) < 2 or exercise_item(message):
        return [], message

    exercises = [part for part in parts if exercise_item(part)]

    return exercises, ", ".join(part for part in parts if part not in exercises) if exercises else message


_NO_UNIT_ANSWER = re.compile(r"^(?:no units?|none|no|nothing|skip|n/?a|-)[.!]?$")


def says_no_unit(answer: str) -> bool:
    """"no unit", "none", "skip": the user chose to leave the unit empty."""

    return _NO_UNIT_ANSWER.match(_squash(answer)) is not None


_QUESTIONS = (
    ("amount", re.compile(r"^How much was it\?$")),
    ("category", re.compile(r"^What was (?:the .{1,30}|that) for\?$")),
    ("unit", re.compile(r"^What unit is the .{1,30} in[?] [(]for example")),
    ("unit_all", re.compile(r"^What unit are the [0-9]+ amounts")),
    ("detail", re.compile(r"^What did you do for the .{1,45}[?] [(]for example")),
    ("which", re.compile(r"^I found \d+ .{1,45} records?")),
    ("what", re.compile(r"^What should the .{1,45} record become\?")),
    ("target", re.compile(r"^Which record do you want to change\?")),
)


def question_kind(text: str) -> str | None:
    """Which of our own questions a reply is ("amount", "category", "unit",
    "which", "what", "target"), or None. The answer to one of these goes with
    the message before it."""

    reply = _AFTER_DELETE.sub("", (text or "").strip())

    if offered_list(reply):  # it ends a normal answer, so it is not at the start
        return "offer"

    return next((kind for kind, pattern in _QUESTIONS if pattern.match(reply)), None)


# ---------- Changing an older record ----------

_ABOUT_AMOUNT = (
    re.compile(r"^What was the (.{1,30}?) for[?]$"),
    re.compile(r"^What unit is the (.{1,30}?) in[?] [(]for example"),
)


def question_amount(text: str) -> str:
    """The amount one of our questions is about ("What was the 300 for?" gives
    "300"), or "" when it is not about one amount."""

    for pattern in _ABOUT_AMOUNT:
        found = pattern.match((text or "").strip())

        if found:
            return found.group(1)

    return ""


def answer_phrase(kind: str, question: str, reply: str) -> str:
    """The user's answer, worded so it is clear which item it is about when the
    question named an amount ("the 300 was for coffee")."""

    amount = question_amount(question)

    if amount and kind == "category":
        return f"the {amount} was for {reply}"

    if amount and kind == "unit":
        return f"the {amount} is in {reply}"

    return reply


_CHANGE = re.compile(r"^(?:(?:please|hey|so|and|can you|could you|i want to|i need to) )*(?:change|update|edit|correct|fix|modify)\b")


def is_change_request(message: str) -> bool:
    """"change my lunch to 500", "update yesterday's coffee to 250"."""

    text = _squash(message)

    return 0 < len(text) <= MAX_MESSAGE_CHARS and _CHANGE.match(text) is not None


def ground_target(item: dict, message: str, today: date) -> dict:
    """Which record a change request means: {"category", "day"}, each None unless
    the words are in the user's own message."""

    text = _squash(message)
    category = _tidy(item.get("target_category"), MAX_CATEGORY_CHARS)
    words = _squash(item.get("target_date_words"))

    return {
        "category": category if category and category in text else None,
        "day": journal_dates.resolve(words, today) if words and words in text else None,
    }


def total_sentence(rows: list[dict], label: str) -> str:
    lines = [
        f"- {row['category']}: {(_number(row['total']) + ' ' + row['unit']).strip()} ({_count(row['count'])})"
        for row in rows
    ]

    return f"Your totals for {label}:\n" + "\n".join(lines)


def lists_total_sentence(parts: list[tuple[str, list[dict]]], label: str) -> str:
    """The totals of one or more lists, each on its own, then the final total added up here:
    [(list name, the rows of its totals)]. Never model text."""

    lines = [f"Your totals for {' and '.join(name for name, _ in parts)} ({label}):"]
    sums: dict[str, list] = {}

    for name, rows in parts:
        lines.append(f"{name}:")

        if not rows:
            lines.append("- no records")

        for row in rows:
            lines.append(f"- {row['category']}: {(_number(row['total']) + ' ' + row['unit']).strip()} ({_count(row['count'])})")
            line = sums.setdefault(row["unit"], [Decimal(0), 0])
            line[0] += row["total"]
            line[1] += row["count"]

    if sums:
        said = "; ".join(f"{(_number(total) + ' ' + unit).strip()} ({_count(count)})" for unit, (total, count) in sorted(sums.items()))
        lines.append(("Final total: " if len(parts) > 1 else "Total: ") + said)

    return chr(10).join(lines)


def no_records(label: str) -> str:
    return f"No records found for {label}."


def card_intro(count: int) -> str:
    if count == 1:
        return "Here is what I will save. Please check it below and approve it."

    return f"Here are the {count} records I will save. Please check them below and approve them."


def which_record_text(rows: list[dict], label: str, matched: int | None = None) -> str:
    """The records that fit, newest first, and how to pick one."""

    shown = rows[:5]
    lines = "\n".join(f"- {describe(row)}" for row in shown)
    count = matched if matched is not None else len(rows)
    more = f" (the newest {len(shown)} are shown)" if count > len(shown) else ""

    return (
        f"I found {count} {label} records{more}:\n{lines}\n"
        "Which one do you mean? Say its date, for example yesterday or 5 Dec, "
        "or change it on the Tracker page."
    )


def change_what_text(category: str) -> str:
    return f"What should the {category} record become? For example: change my {category} to 500."


def change_which_text() -> str:
    return "Which record do you want to change? Name its category, for example: change my lunch to 500."


def no_record_to_change(category: str, day: date | None) -> str:
    where = f" on {day.isoformat()}" if day else ""

    return f"I could not find a {category} record{where}. Nothing was changed."


def nothing_to_correct() -> str:
    return "I don't see an earlier record in this chat to correct, so nothing was saved."


def describe(record: dict) -> str:
    """"450 inr lunch on 2026-12-09" (an empty unit leaves no gap)."""

    what = " ".join(p for p in (_number(record["amount"]), record["unit"], record["category"]) if p)

    return f"{what} on {record['date'].isoformat()}"


def already_saved(record: dict) -> str:
    return f"That looks like a repeat: {describe(record)} is already saved, so nothing new was saved."
