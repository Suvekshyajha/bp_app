"""What the records service accepts. It does not trust its callers.

The chat and the pages both check what they send, and this checks again: this
service is the one place that writes the data, so a bug or a wrong call in
another service must not be able to store something invalid.
"""

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from common.sanitize import strip_hidden_characters

MAX_AMOUNT = Decimal("1000000000")
MAX_DECIMALS = 4
MAX_CATEGORY_CHARS = 40
MAX_UNIT_CHARS = 20
MAX_ID_CHARS = 64
MAX_SPACE_NAME_CHARS = 40
EARLIEST_DATE = date(1970, 1, 1)

_CURRENCY = re.compile(r"[₹$€£\s]|^(?:rs\.?|inr|usd|eur|gbp)|(?:rs\.?|inr|usd|eur|gbp|rupees)$", re.IGNORECASE)


def amount(text: str, allow_zero: bool = False) -> Decimal | None:
    """A plain number (a currency sign or word and thousands commas are dropped),
    finite, not negative, at most 1,000,000,000 and 4 decimals. Zero only when
    allowed (a checklist item not priced yet, a workout with details). Else None."""

    plain = _CURRENCY.sub("", str(text or "")).replace(",", "")

    if not re.fullmatch(r"\d{1,10}(?:\.\d{1,%d})?" % MAX_DECIMALS, plain):
        return None

    try:
        value = Decimal(plain)
    except InvalidOperation:
        return None

    if value > MAX_AMOUNT or (value < 0) or (value == 0 and not allow_zero):
        return None

    return value


def text(raw: str, limit: int) -> str | None:
    """A unit or category as it is saved: trimmed, lower case, one space between
    words, no leading #, no hidden characters. None when it is too long."""

    clean = " ".join(strip_hidden_characters(raw or "").strip().lstrip("#").lower().split())

    return clean if len(clean) <= limit else None


def unit(raw: str, limit: int) -> str | None:
    """A unit as it is saved: the user's own case ("Rs", "INR") is kept, because
    chat replies show it that way; units are compared ignoring case everywhere.
    Trimmed, one space between words, no leading #, no hidden characters. None when too long."""

    clean = " ".join(strip_hidden_characters(raw or "").strip().lstrip("#").split())

    return clean if len(clean) <= limit else None


def day(value: str) -> date | None:
    """A real day between 1970 and tomorrow (a day ahead of UTC is still "today" east of it)."""

    try:
        found = date.fromisoformat(value)
    except (ValueError, TypeError):
        return None

    latest = datetime.now(timezone.utc).date() + timedelta(days=1)

    return found if EARLIEST_DATE <= found <= latest else None


def any_day(value: str) -> date | None:
    """A real day, for searching (no limit on how far it reaches), or None."""

    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def identifier(value: str) -> str | None:
    """An id as the browser or the chat makes it (a UUID, or text made from one),
    short and made of plain characters, else None."""

    return value if value and len(value) <= MAX_ID_CHARS and re.fullmatch(r"[A-Za-z0-9_.:-]+", value) else None


def space_name(raw: str) -> str | None:
    """A space's name as it is saved: no hidden characters, one space between words. None when it is too long
    or shows nothing (joiners are kept, because scripts such as Nepali need them, but do not count as a name)."""

    clean = " ".join(strip_hidden_characters(raw or "").split())
    visible = any(unicodedata.category(char) != "Cf" and not char.isspace() for char in clean)

    return clean if visible and len(clean) <= MAX_SPACE_NAME_CHARS else None


def study_today(value: str, now: date | None = None) -> date | None:
    """The day a study review happens, as the browser sends it: a real day within one day of now
    (UTC), so a caller cannot move the schedule years ahead or back. Else None."""

    try:
        found = date.fromisoformat(value)
    except (ValueError, TypeError):
        return None

    base = now or datetime.now(timezone.utc).date()

    return found if abs((found - base).days) <= 1 else None


def future_day(value: str, begun: bool = False) -> date | None:
    """A real day from yesterday (it may still be today west of UTC) up to five years ahead, else None. With
    `begun` it may lie behind: the first day of something that repeats."""

    try:
        found = date.fromisoformat(value)
    except (ValueError, TypeError):
        return None

    today = datetime.now(timezone.utc).date()

    first = date(2000, 1, 1) if begun else today - timedelta(days=1)

    return found if first <= found <= today + timedelta(days=5 * 366) else None


def rule_day(value: str) -> date | None:
    """A real day for a rule to start or end on: it may have begun long ago when the rule is changed."""

    try:
        found = date.fromisoformat(value)
    except (ValueError, TypeError):
        return None

    return found if date(2000, 1, 1) <= found <= datetime.now(timezone.utc).date() + timedelta(days=50 * 366) else None


def study_grade(value: str) -> str | None:
    """One of the three grades, exactly as written in lower case, else None."""

    return value if value in ("again", "good", "easy") else None


def study_origin(value: str) -> str | None:
    """Where a card came from. Empty means "notes"; an unknown value gives None."""

    value = value or "notes"

    return value if value in ("notes", "own", "web", "ai") else None


def study_text(raw: str, max_chars: int) -> str | None:
    """A question, answer or passage: no hidden characters, trimmed, not empty, within the limit. Else None."""

    clean = strip_hidden_characters(raw or "").strip()

    return clean if clean and len(clean) <= max_chars else None
