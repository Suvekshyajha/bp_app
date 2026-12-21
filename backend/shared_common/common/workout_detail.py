"""Workout details kept next to a record: sets, reps, weight and minutes.

The shape and limits of the details, checked in one place: the records service
checks what it stores with these, and the chat checks what it proposes with
the same ones. Every field is optional; anything invalid is left out.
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


def dumps(detail: dict | None) -> str | None:
    """The details as text for the database; None when there are none."""

    found = clean(detail)

    return json.dumps(found, separators=(",", ":")) if found else None


def loads(text: str | None) -> dict:
    try:
        return clean(json.loads(text)) if text else {}
    except (ValueError, TypeError):
        return {}
