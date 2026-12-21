"""Rates between the user's units: "1 INR = 1.6 Rs", through the records service.

The user says the rate; nothing is looked up. A rate works both ways, units are
compared ignoring case, and a chain (A to B, B to C) is not followed. The
records service stores them and checks them; converting an amount is plain
arithmetic and stays here. Never log a unit or a rate.
"""

from decimal import Decimal

import records_client
import records_pb2

MAX_RATES_PER_USER = 50
MAX_UNIT_CHARS = 12


def key(unit: str) -> str:
    """A unit as compared: one space between words, lower case."""

    return " ".join(str(unit or "").split()).casefold()


def set_rate(user_id: str, amount_a: Decimal, unit_a: str, amount_b: Decimal, unit_b: str) -> bool:
    """Save "amount_a unit_a = amount_b unit_b", replacing the rate the user
    already gave for the same two units. False when it is not sensible or the user is at the cap."""

    return records_client.call("SetRate", records_pb2.SetRateRequest(
        user_id=user_id, amount_a=str(amount_a), unit_a=unit_a or "", amount_b=str(amount_b), unit_b=unit_b or "",
    )).saved


def table(user_id: str) -> dict[tuple[str, str], Decimal]:
    """{(from, to): how many `to` make one `from`}, both directions, units as keys."""

    reply = records_client.call("ListRates", records_pb2.UserRequest(user_id=user_id))

    return {(rate.from_unit, rate.to_unit): Decimal(rate.per) for rate in reply.rates}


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

    return set(records_client.call("UnitsInUse", records_pb2.UserRequest(user_id=user_id)).values)
