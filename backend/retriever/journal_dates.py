"""Calendar days for journal entries, worked out by code.

The model only copies the date words a user wrote ("yesterday", "last
Friday"); this module turns them into one day. Anything vague or unknown
gives None: the user then checks the day on the approval card.
"""

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# How far back a chat message can date an entry
MAX_DAYS_BACK = 366

_ZONE = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+){0,2}$")

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = {
    name: number
    for number, names in enumerate(
        [("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
         ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
         ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
         ("dec", "december")],
        start=1,
    )
    for name in names
}
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}

_TODAY = re.compile(r"^(today|tonight|this (morning|afternoon|evening)|earlier today|now|just now)$")
_YESTERDAY = re.compile(r"^(yesterday( (morning|afternoon|evening|night))?|last night)$")
_DAYS_AGO = re.compile(r"^(\d{1,3}|one|two|three|four|five|six|seven) days? ago$")
_WEEKDAY = re.compile(r"^(on |last |this past )?(" + "|".join(_WEEKDAYS) + r")$")
_DAY_MONTH = re.compile(r"^(?:on )?(\d{1,2})(?:st|nd|rd|th)? (?:of )?([a-z]+)$")
_MONTH_DAY = re.compile(r"^(?:on )?([a-z]+) (\d{1,2})(?:st|nd|rd|th)?$")


def local_today(zone_name: str, now: datetime | None = None) -> date:
    """Today in the user's time zone (the browser's name for it). The
    server's clock is used, so a wrong device clock does not matter. An
    unknown zone gives UTC."""

    now = now or datetime.now(timezone.utc)

    if zone_name and len(zone_name) <= 64 and _ZONE.match(zone_name):
        try:
            return now.astimezone(ZoneInfo(zone_name)).date()
        except Exception:  # unknown zone or no zone database
            pass

    return now.astimezone(timezone.utc).date()


def _latest(today: date, month: int, day: int) -> date | None:
    """The most recent month/day on or before today (this year or earlier)."""

    for year in range(today.year, today.year - 8, -1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue  # Feb 29 in a common year; a bad day fails every year

        if candidate <= today:
            return candidate

    return None


def _words_to_day(words: str, today: date) -> date | None:
    if not words or _TODAY.match(words):
        return today

    if _YESTERDAY.match(words):
        return today - timedelta(days=1)

    if words == "the day before yesterday" or words == "day before yesterday":
        return today - timedelta(days=2)

    if match := _DAYS_AGO.match(words):
        number = match.group(1)
        return today - timedelta(days=int(number) if number.isdigit() else _NUMBERS[number])

    if match := _WEEKDAY.match(words):
        back = (today.weekday() - _WEEKDAYS.index(match.group(2))) % 7

        # "last Friday" on a Friday is a week ago; "Friday" is today
        if back == 0 and match.group(1) in ("last ", "this past "):
            back = 7

        return today - timedelta(days=back)

    try:
        return date.fromisoformat(words)
    except ValueError:
        pass

    for pattern, day_first in ((_DAY_MONTH, True), (_MONTH_DAY, False)):
        if match := pattern.match(words):
            day, month = (match.group(1), match.group(2)) if day_first else (match.group(2), match.group(1))
            month_number = _MONTHS.get(month)
            return _latest(today, month_number, int(day)) if month_number else None

    return None


def resolve(words: str, today: date) -> date | None:
    """The day the date words point at, or None when they are vague,
    unknown, in the future or too long ago."""

    words = " ".join(re.sub(r"[^\w\s-]", " ", (words or "").lower()).split())
    day = _words_to_day(words, today)

    if day is None or day > today or (today - day).days > MAX_DAYS_BACK:
        return None

    return day


# ---------- Questions about the journal ----------

_SAVE = re.compile(
    r"\b(?:save|add|put|log|record|write|note|enter|keep)\b[^.?!]*\b(?:to|in|into) (?:the |my )?(?:journal|diary)\b"
    r"|\b(?:log this|log that|journal this|journal that)\b"
)
_ASKS = re.compile(
    r"^(?:(?:please|hey|so|and|can you|could you) )*"
    r"(?:what|when|which|did i|have i|show|list|summari[sz]e|tell me|give me|find|how many|how often"
    r"|search|look (?:up|for|through)|pull up|recap|review)\b"
)
_NAMES_JOURNAL = re.compile(
    r"\b(?:my (?:journal|diary|entries)|(?:the|in) journal|journal entries|entries (?:about|on|from)"
    r"|did i log|have i logged|i logged)\b"
)
_ACTIVITY = re.compile(
    r"\bwhat (?:all )?(?:did i (?:get done|do|accomplish|achieve|finish|complete)"
    r"|have i (?:done|got done|accomplished|achieved|finished|completed))\b"
)
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))
_PERIOD = re.compile(
    # one named day: read by the same rules as a new entry's date words
    r"\b(?:(?:on )?(?P<exact>day before yesterday|the day before yesterday|last night"
    r"|(?:\d{1,3}|" + "|".join(_NUMBERS) + r") days? ago"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}(?:st|nd|rd|th)? (?:of )?(?:" + _MONTH_NAMES + r")"
    r"|(?:" + _MONTH_NAMES + r") \d{1,2}(?:st|nd|rd|th)?)"
    r"|(?P<day>today|yesterday)"
    r"|(?:(?:in|during|over|for|so far) )*(?:the )?(?P<which>this|last) (?P<unit>week|month|year)"
    r"|(?:in |over |during )?(?:the )?(?:last|past) (?P<count>\d{1,3}) days"
    r"|(?:in|during) (?P<month>" + _MONTH_NAMES + r")(?: (?P<year>\d{4}))?"
    r"|(?:on|last) (?P<weekday>" + "|".join(_WEEKDAYS) + r"))\b"
)


def asks_to_save(message: str) -> bool:
    text = (message or "").lower().strip()
    # "what did I write in my journal" asks; it does not ask to save
    return not _ASKS.match(text) and _SAVE.search(text) is not None


def _period(found: re.Match, today: date) -> tuple[date, date] | None:
    if words := found["exact"]:
        when = resolve(words, today)
        return (when, when) if when else None

    if day := found["day"]:
        when = today if day == "today" else today - timedelta(days=1)
        return when, when

    if unit := found["unit"]:
        back = found["which"] == "last"

        if unit == "week":
            start = today - timedelta(days=today.weekday() + (7 if back else 0))
            return start, min(start + timedelta(days=6), today)

        if unit == "month":
            end = today.replace(day=1) - timedelta(days=1) if back else today
            return end.replace(day=1), end

        year = today.year - back
        return date(year, 1, 1), min(date(year, 12, 31), today)

    if count := found["count"]:
        return today - timedelta(days=max(int(count), 1) - 1), today

    if month := found["month"]:
        number = _MONTHS[month]
        year = int(found["year"] or (today.year if number <= today.month else today.year - 1))

        if not 1900 <= year <= today.year:
            return None

        after = date(year + (number == 12), number % 12 + 1, 1)
        return date(year, number, 1), min(after - timedelta(days=1), today)

    back = (today.weekday() - _WEEKDAYS.index(found["weekday"])) % 7 or 7
    when = today - timedelta(days=back)
    return when, when


def _normalised(message: str) -> str:
    return " ".join(re.sub(r"[^\w\s'-]", " ", (message or "").lower()).split())


def period_in(text: str, today: date) -> tuple[date, date] | None:
    """The days a message names ("this week", "last month", "in March",
    "yesterday"), or None when it names none that can be read. Used by the
    number trackers; the journal reads the same words in read_question."""

    found = _PERIOD.search(_normalised(text))

    return _period(found, today) if found else None


def period_words(text: str) -> str:
    """The words that named the days, for a reply to repeat ("this week")."""

    found = _PERIOD.search(_normalised(text))

    return found.group(0).strip() if found else ""


def read_question(message: str, today: date) -> dict | None:
    """{"from", "to", "topic"} when the message asks about the journal, else
    None. Read by code, so an ordinary question costs nothing."""

    text = " ".join(re.sub(r"[^\w\s'-]", " ", (message or "").lower()).split())

    if len(text) > 200 or not _ASKS.match(text):
        return None

    found = _PERIOD.search(text)
    days = _period(found, today) if found else None

    # A date that cannot be read must not turn into a search of everything
    if found and not days:
        return None

    rest = " ".join((text[: found.start()] + " " + text[found.end():]).split()) if found else text
    named = _NAMES_JOURNAL.search(text) is not None

    if not named:
        activity = _ACTIVITY.search(rest)

        # "what did I do this week", not "what did I do wrong in this code today"
        if not activity or not days:
            return None

        after = rest[activity.end():].strip()

        if after and not after.startswith(("about ", "on ", "for ")):
            return None

    rest = re.sub(r"\b(?:in|from) (?:my|the) (?:journal|diary|entries)\b", " ", rest)
    topic = re.search(r"\b(?:about|regarding|on|for|mention|mentioned)\s+(.+)$", " ".join(rest.split()))
    words = topic.group(1) if topic else ""
    words = re.sub(r"\b(?:my|the|journal|diary|entries|entry)\b", " ", words)

    return {
        "from": days[0] if days else None,
        "to": days[1] if days else None,
        "topic": " ".join(words.split()),
    }
