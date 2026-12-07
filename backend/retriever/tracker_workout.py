"""Workout details kept next to a record: sets, reps, weight and minutes.

Distance stays in the record's amount and unit ("ran 5 km"); this holds the
rest ("bench press 3x10 at 40 kg in 25 min"). Every field is optional and
checked here; what a model copies out of a message is used only when the user
wrote the same number (`grounded`), so nothing is guessed.
"""

import json
import re
from decimal import Decimal, InvalidOperation

LIMITS = {"sets": 999, "reps": 9999, "minutes": 1440}
MAX_WEIGHT = Decimal("5000")
MAX_WEIGHT_UNIT_CHARS = 10
_WEIGHT = re.compile(r"^\d{1,4}(?:\.\d{1,2})?$")


def _whole(value, limit: int) -> int | None:
    if isinstance(value, bool):
        return None

    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and re.fullmatch(r"\d{1,5}", value.strip()):
        number = int(value)
    else:
        return None

    return number if 1 <= number <= limit else None


def _weight(value) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None

    plain = str(value).strip()

    if not _WEIGHT.match(plain):
        return None

    try:
        number = Decimal(plain)
    except InvalidOperation:
        return None

    if not 0 < number <= MAX_WEIGHT:
        return None

    shown = format(number.normalize(), "f")

    return shown


def clean(raw) -> dict:
    """The valid fields of {"sets", "reps", "weight", "weight_unit", "minutes"},
    tidied; anything invalid or empty is left out. A weight unit needs a weight."""

    if not isinstance(raw, dict):
        return {}

    found: dict = {}

    for field, limit in LIMITS.items():
        number = _whole(raw.get(field), limit)

        if number is not None:
            found[field] = number

    weight = _weight(raw.get("weight"))

    if weight is not None:
        found["weight"] = weight
        unit = " ".join(str(raw.get("weight_unit") or "").strip().lstrip("#").lower().split())[:MAX_WEIGHT_UNIT_CHARS]

        if unit:
            found["weight_unit"] = unit

    return {field: found[field] for field in ("sets", "reps", "weight", "weight_unit", "minutes") if field in found}


def describe(detail: dict) -> str:
    """"3 x 10 at 40 kg, 25 min": the details as one line ("" when there are none)."""

    detail = clean(detail)
    sets, reps = detail.get("sets"), detail.get("reps")

    if sets and reps:
        lead = f"{sets} x {reps}"
    elif sets:
        lead = f"{sets} sets"
    elif reps:
        lead = f"{reps} reps"
    else:
        lead = ""

    load = ""

    if "weight" in detail:
        load = "at " + detail["weight"] + (" " + detail["weight_unit"] if "weight_unit" in detail else "")

    parts = [" ".join(part for part in (lead, load) if part)]

    if "minutes" in detail:
        parts.append(f"{detail['minutes']} min")

    return ", ".join(part for part in parts if part)


def dumps(detail: dict | None) -> str | None:
    """The details as text for the database; None when there are none."""

    found = clean(detail)

    return json.dumps(found, separators=(",", ":")) if found else None


def loads(text: str | None) -> dict:
    try:
        return clean(json.loads(text)) if text else {}
    except (ValueError, TypeError):
        return {}


def normal(message: str) -> str:
    """The message with "3x10" and "40kg" spaced out, so their numbers can be found."""

    spaced = re.sub(r"(?<=\d)\s*[x×*]\s*(?=\d)", " x ", str(message or ""), flags=re.IGNORECASE)

    return re.sub(r"(?<=\d)(?=[A-Za-z])", " ", spaced)


def grounded(raw: dict, message: str) -> dict:
    """The details a model copied out of a message, keeping only the ones whose
    number is in the user's own words (and a weight unit that is too)."""

    import tracker_parse  # here, not at the top: tracker_parse imports this module

    spaced = normal(message)
    numbers = tracker_parse.numbers_in(spaced)
    words = " ".join(spaced.lower().split())
    kept: dict = {}

    for field in ("sets", "reps", "minutes", "weight"):
        found = clean({field: raw.get(field)})

        if field in found and Decimal(str(found[field])) in numbers:
            kept[field] = found[field]

    unit = " ".join(str(raw.get("weight_unit") or "").strip().lower().split())[:MAX_WEIGHT_UNIT_CHARS]

    if "weight" in kept and unit and re.search(r"(?<!\w)" + re.escape(unit) + r"(?!\w)", words):
        kept["weight_unit"] = unit

    return clean(kept)
