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
