"""Rates between the user's units: "1 INR = 1.6 Rs".

The user says the rate; nothing is looked up. A rate works both ways, units
are compared ignoring case, and a chain (A to B, B to C) is not followed. Units
and rates are encrypted at rest, so they are read and compared here, never in
SQL. Every query filters by user_id. Never log a unit or a rate.
"""

import uuid
from decimal import Decimal

from database import SessionLocal
from models import TrackerList, TrackerRecord, UnitRate

MAX_RATES_PER_USER = 50
MAX_UNIT_CHARS = 12
MAX_AMOUNT = Decimal("1e12")
MIN_PER, MAX_PER = Decimal("1e-9"), Decimal("1e9")


def key(unit: str) -> str:
    """A unit as compared: one space between words, lower case."""

    return " ".join(str(unit or "").split()).casefold()


def _valid(amount: Decimal) -> bool:
    return amount.is_finite() and Decimal(0) < amount < MAX_AMOUNT


def set_rate(user_id: str, amount_a: Decimal, unit_a: str, amount_b: Decimal, unit_b: str) -> bool:
    """Save "amount_a unit_a = amount_b unit_b", replacing the rate the user
    already gave for the same two units. False when a number is not above 0,
    a unit is empty or too long, the units are the same, the rate is absurd,
    or the user is at the cap."""

    a, b = key(unit_a), key(unit_b)

    if not (_valid(amount_a) and _valid(amount_b)) or not a or not b or a == b:
        return False

    if len(a) > MAX_UNIT_CHARS or len(b) > MAX_UNIT_CHARS:
        return False

    per = amount_b / amount_a  # how many of b make one a

    if not MIN_PER <= per <= MAX_PER:
        return False

    with SessionLocal() as db:
        rows = db.query(UnitRate).filter(UnitRate.user_id == user_id).all()
        same = next((r for r in rows if {r.unit_a, r.unit_b} == {a, b}), None)

        if same is not None:
            same.unit_a, same.unit_b, same.per = a, b, str(per)
        elif len(rows) >= MAX_RATES_PER_USER:
            return False
        else:
            db.add(UnitRate(id=str(uuid.uuid4()), user_id=user_id, unit_a=a, unit_b=b, per=str(per)))

        db.commit()

    return True


def table(user_id: str) -> dict[tuple[str, str], Decimal]:
    """{(from, to): how many `to` make one `from`}, both directions, units as keys."""

    found: dict[tuple[str, str], Decimal] = {}

    with SessionLocal() as db:
        for row in db.query(UnitRate).filter(UnitRate.user_id == user_id).all():
            per = Decimal(row.per)
            found[(row.unit_a, row.unit_b)] = per
            found[(row.unit_b, row.unit_a)] = 1 / per

    return found


def convert(amount: Decimal, from_unit: str, to_unit: str, rates: dict) -> Decimal | None:
    """The amount in `to_unit`, or None when there is no rate. A missing unit
    on either side means "no conversion needed"; so do equal units."""

    start, end = key(from_unit), key(to_unit)

    if not start or not end or start == end:
        return amount

    rate = rates.get((start, end))

    return None if rate is None else amount * rate


def units_in_use(user_id: str) -> set[str]:
    """The units the user already uses: on budgets and on records (lower case)."""

    with SessionLocal() as db:
        used = {key(row.budget_unit) for row in db.query(TrackerList).filter(TrackerList.user_id == user_id).all()}
        used |= {key(row.unit) for row in db.query(TrackerRecord).filter(TrackerRecord.user_id == user_id).all()}

    used.discard("")

    return used
