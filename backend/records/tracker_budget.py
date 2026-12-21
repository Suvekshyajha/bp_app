"""A budget on a spending list, and where it stands.

Only the budget is stored (on the list). Spent, planned and what is left are
worked out from the user's own records every time, in Decimal, so an edit, a
delete, an untick or a retry can never leave them wrong. Amounts leave this
module as text. Every query filters by user_id; never log amounts or names.
"""

from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

import tracker_lists
import tracker_rates
import tracker_repo

MAX_BUDGET = Decimal("1e12")
MAX_UNIT_CHARS = 12


def _text(amount: Decimal) -> str:
    """A number as plain text: no exponent, no trailing zeros."""

    return format(amount.normalize(), "f")


def money(amount: Decimal, unit: str) -> str:
    """"5,000" or "1,234.5 Rs", for the replies."""

    number = format(amount.normalize(), ",f")

    return f"{number} {unit}" if unit else number


def set_budget(user_id: str, list_id: str, amount: Decimal, unit: str) -> dict | None:
    """Set or change a spending list's budget. None when the amount is not a
    number above 0 (and below a sane limit), or the list is not theirs or is
    not a spending list."""

    if not amount.is_finite() or not Decimal(0) < amount < MAX_BUDGET:
        return None

    unit = " ".join(str(unit or "").split())[:MAX_UNIT_CHARS]

    return tracker_lists.write_budget(user_id, list_id, _text(amount), unit)


def clear_budget(user_id: str, list_id: str) -> bool:
    """Remove the budget; the list and its records stay. False when it is not theirs."""

    return tracker_lists.write_budget(user_id, list_id, None, "") is not None


CENTS = Decimal("0.01")


def _value(record: dict, unit: str, rates: dict) -> tuple[Decimal | None, bool]:
    """(what the record is worth in the budget's unit, whether it was converted).
    A record in the budget's unit, with no unit, or on a budget with no unit
    counts as it is. Another unit is converted with the user's rate and rounded
    to 2 decimals; with no rate the value is None (left out)."""

    if not unit or not record["unit"] or tracker_rates.key(record["unit"]) == tracker_rates.key(unit):
        return record["amount"], False

    worth = tracker_rates.convert(record["amount"], record["unit"], unit, rates)

    if worth is None:
        return None, False

    return worth.quantize(CENTS, rounding=ROUND_HALF_UP), True


def status(user_id: str, list_id: str) -> dict | None:
    """Where the budget stands, amounts as text. None when the list is not the
    user's or has no budget.

    On a checklist only ticked items are spent; the priced items not yet
    ticked are "planned". On any other list every record is spent."""

    found = tracker_lists.get_list(user_id, list_id)

    if found is None or not found["budget"]:
        return None

    budget, unit, checklist = Decimal(found["budget"]), found["budget_unit"], found["checklist"]
    records = tracker_repo.list_records(
        user_id, None, None, None, tracker_repo.MAX_RECORDS_PER_USER, list_id=list_id,
    )["items"]
    records.reverse()  # oldest first, the order a shopping list reads in

    rates = tracker_rates.table(user_id)
    spent = planned = Decimal(0)
    skipped = 0
    missing: list[str] = []
    converted: list[str] = []

    for record in records:
        worth, changed = _value(record, unit, rates)
        planned_only = checklist and not record["done"]

        if worth is None:
            if record["amount"] <= 0:
                continue  # no price yet: nothing to convert, so no rate is needed

            if not planned_only:
                skipped += 1

            if record["unit"] not in missing:
                missing.append(record["unit"])

            continue

        if changed and record["unit"] not in converted:
            converted.append(record["unit"])

        if planned_only:
            if record["amount"] > 0:
                planned += worth
        else:
            spent += worth

    remaining = budget - spent

    return {
        "list_id": list_id,
        "list_name": found["name"],
        "checklist": checklist,
        "budget": _text(budget),
        "unit": unit,
        "spent": _text(spent),
        "planned": _text(planned),
        "remaining": _text(remaining),
        "over": remaining < 0,
        "skipped": skipped,
        "missing": missing,
        "converted": converted,
        "items": [
            {"id": r["id"], "name": r["category"], "amount": _text(r["amount"]), "unit": r["unit"], "done": r["done"]}
            for r in records
        ] if checklist else [],
    }


def snapshot(user_id: str, list_id: str) -> dict | None:
    """The status as a card: the numbers, the fixed one-line text and when it
    was true. What is saved with a chat message. None without a budget."""

    card = status(user_id, list_id)

    if card is None:
        return None

    return {**card, "sentence": sentence(card), "as_of": datetime.now(timezone.utc).isoformat()}


def sentence(card: dict) -> str:
    """"Groceries: 1,200 left of 5,000." or "Groceries is over budget by 300." Fixed text."""

    unit = card["unit"]
    name = card["list_name"]

    if card["over"]:
        text = f"{name} is over budget by {money(abs(Decimal(card['remaining'])), unit)}."
    else:
        text = f"{name}: {money(Decimal(card['remaining']), unit)} left of {money(Decimal(card['budget']), unit)}."

    # A checklist: items not ticked yet are not spent, but they may already add up to more than is left
    coming = Decimal(card["spent"]) + Decimal(card["planned"]) - Decimal(card["budget"])

    if not card["over"] and coming > 0:
        text += (
            f" The items still to buy come to {money(Decimal(card['planned']), unit)}"
            f" and would go over the budget by {money(coming, unit)}."
        )

    if card.get("converted"):
        text += f" Converted from {', '.join(card['converted'])}."

    if card.get("missing"):
        text += (
            f" Not counted yet (no rate): {', '.join(card['missing'])}."
            f" Tell me the rate, for example: 1 {unit} = 1.6 {card['missing'][0]}."
        )

    return text
