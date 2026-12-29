"""When something that repeats happens next: plain code, used by reminders and recurring expenses.

A rule is a start day and how often it repeats. A monthly rule keeps the day of its start: the 31st becomes the
last day of a short month and the 31st again after it. A time of day belongs to a time zone, so "9:00 every day"
stays 9:00 there when summer time begins or ends.
"""

import calendar
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

REPEATS = ("none", "daily", "weekly", "monthly")


def zone(name: str) -> ZoneInfo | None:
    """A time zone by its name ("Asia/Kathmandu"), or None."""

    if not re.fullmatch(r"[A-Za-z0-9_+-]{1,30}(/[A-Za-z0-9_+-]{1,30}){0,2}", name or ""):
        return None

    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return None


def clock(text: str) -> time | None:
    """A time of day written "HH:MM" (24 hours), or None."""

    if not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", text or ""):  # \d would take digits of any script
        return None

    return time.fromisoformat(text)


def _in_month(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def next_day(repeat: str, start: date, from_day: date) -> date | None:
    """The first day of the rule on or after `from_day`; None when a rule that does not repeat is over."""

    if repeat not in REPEATS:
        raise ValueError(f"Unknown repeat: {repeat!r}")

    if from_day <= start:
        return start

    if repeat == "none":
        return None

    if repeat == "daily":
        return from_day

    if repeat == "weekly":
        return from_day + timedelta(days=(start - from_day).days % 7)

    found = _in_month(from_day.year, from_day.month, start.day)

    if found >= from_day:
        return found

    after = from_day.replace(day=1) + timedelta(days=32)

    return _in_month(after.year, after.month, start.day)


def moment(day: date, at: time, place: ZoneInfo) -> datetime:
    """That time on that day in that zone, as UTC without a label (the way the database keeps times). A time that
    summer time skips becomes the same distance after the jump; one that happens twice is the first."""

    return datetime.combine(day, at, tzinfo=place).astimezone(timezone.utc).replace(tzinfo=None)


def next_moment(repeat: str, start: date, at: time, place: ZoneInfo, after: datetime) -> datetime | None:
    """The first time of the rule later than `after` (UTC without a label), or None when there is none."""

    # A day early: the calendar day in the zone may be behind the one in UTC
    day = next_day(repeat, start, after.date() - timedelta(days=1))

    while day is not None:
        found = moment(day, at, place)

        if found > after:
            return found

        day = next_day(repeat, start, day + timedelta(days=1))

    return None
