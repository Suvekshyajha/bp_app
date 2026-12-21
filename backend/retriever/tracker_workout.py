"""Workout details kept next to a record: sets, reps, weight and minutes.

Distance stays in the record's amount and unit ("ran 5 km"); this holds the
rest ("bench press 3x10 at 40 kg in 25 min"). Every field is optional and
checked here; what a model copies out of a message is used only when the user
wrote the same number (`grounded`), so nothing is guessed.
"""

import json
import re
from decimal import Decimal, InvalidOperation

from common.workout_detail import (  # noqa: F401  (the same names as before)
    LIMITS, MAX_WEIGHT, MAX_WEIGHT_UNIT_CHARS, _WEIGHT, _weight, _whole, clean, dumps, loads,
)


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
