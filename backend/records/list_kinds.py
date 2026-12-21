"""The extra list kinds and what a record in each of them must look like.

A record is always an amount, a unit, a category and a day; the kind of its list decides what is allowed:

- habit: amount 1, no unit, the category is the habit ("meditate"). Once a day per habit.
- reading: amount 1, unit "book", the category is the title.
- total ("water") and average ("sleep"): an amount above 0 with a unit.

Creating a list of an extra kind needs RECORDS_EXTRA_KINDS_ENABLED=true; lists that exist keep working when it is off.
This service is the only place that writes records, so these rules are checked here and nowhere else counts.
"""

import os
from decimal import Decimal

import validation

EXTRA = ("habit", "total", "average", "reading")


def enabled() -> bool:
    """Whether new lists of an extra kind may be made. Read on every call, so a restart is not needed to change it."""

    return os.getenv("RECORDS_EXTRA_KINDS_ENABLED", "").strip().lower() in ("1", "true", "yes")


def shape_error(kind: str, amount: str, unit: str, category: str) -> str | None:
    """Why a record does not fit a list of this kind (None when it does, and for the older kinds)."""

    if kind not in EXTRA:
        return None

    value = validation.amount(amount)
    unit = " ".join(str(unit or "").split())

    if kind == "habit":
        if value != Decimal(1) or unit:
            return "A habit is logged as done: an amount of 1 and no unit."
    elif kind == "reading":
        if value != Decimal(1) or unit.casefold() != "book":
            return 'A book is logged as an amount of 1 with the unit "book".'
    elif value is None or not unit:
        return "This list needs an amount above 0 and a unit."

    return None
