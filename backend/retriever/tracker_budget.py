"""A budget on a spending list, through the records service.

Only the budget is stored (on the list). Spent, planned and what is left are
worked out by the records service from the user's own records every time, in
Decimal, so an edit, a delete, an untick or a retry can never leave them wrong.
Amounts leave it as text. Never log amounts or names.
"""

from datetime import timezone
from decimal import Decimal

import records_client
import records_convert as convert
import records_pb2
from common.budget_text import money, sentence  # noqa: F401  (the fixed texts)

MAX_BUDGET = Decimal("1e12")
MAX_UNIT_CHARS = 12


def _text(amount: Decimal) -> str:
    return format(amount.normalize(), "f")


def set_budget(user_id: str, list_id: str, amount: Decimal, unit: str) -> dict | None:
    """Set or change a spending list's budget. None when the amount is not a
    number above 0 (and below a sane limit), or the list is not theirs or is not a spending list."""

    if not amount.is_finite() or not Decimal(0) < amount < MAX_BUDGET:
        return None

    reply = records_client.call("SetBudget", records_pb2.SetBudgetRequest(
        user_id=user_id, list_id=list_id, amount=_text(amount), unit=unit or "",
    ))

    return convert.tracker_list(reply.list) if reply.found else None


def clear_budget(user_id: str, list_id: str) -> bool:
    """Remove the budget; the list and its records stay. False when it is not theirs."""

    return records_client.call("ClearBudget", records_pb2.TrackerListIdRequest(user_id=user_id, list_id=list_id)).deleted


def _card(message) -> dict:
    return {
        "list_id": message.list_id, "list_name": message.list_name, "checklist": message.checklist,
        "budget": message.budget, "unit": message.unit, "spent": message.spent, "planned": message.planned,
        "remaining": message.remaining, "over": message.over, "skipped": message.skipped,
        "missing": list(message.missing), "converted": list(message.converted),
        "items": [
            {"id": i.id, "name": i.name, "amount": i.amount, "unit": i.unit, "done": i.done} for i in message.items
        ] if message.checklist else [],
    }


def _status(user_id: str, list_id: str):
    reply = records_client.call("GetBudgetStatus", records_pb2.TrackerListIdRequest(user_id=user_id, list_id=list_id))

    return reply.status if reply.found else None


def status(user_id: str, list_id: str) -> dict | None:
    """Where the budget stands, amounts as text. None when the list is not the
    user's or has no budget."""

    found = _status(user_id, list_id)

    return _card(found) if found else None


def snapshot(user_id: str, list_id: str) -> dict | None:
    """The status as a card: the numbers, the fixed one-line text and when it
    was true. What is saved with a chat message. None without a budget."""

    found = _status(user_id, list_id)

    if found is None:
        return None

    return {**_card(found), "sentence": found.sentence, "as_of": found.as_of.ToDatetime(tzinfo=timezone.utc).isoformat()}
