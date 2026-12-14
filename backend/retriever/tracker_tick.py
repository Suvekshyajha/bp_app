"""Ticking items off a checklist by code, and what a budget makes of it.

On a list with a budget the reply also says where the budget stands, and an
item with no price yet is not ticked until the user says what it cost. Every
query filters by user_id; never log an item name or an amount.
"""

import re
from decimal import Decimal

import tracker_budget
import tracker_lists
import tracker_repo

PRICE_QUESTION = "How much was the {name}?"
PRICE_ASKED = re.compile(r"How much was the (?P<name>[^?]{1,60})\?$")
BAD_PRICE = "A price has to be a number, 0 or more, for example: I bought milk for 60."
NOT_A_PRICE = "That is not a price. Say a number, for example: set the price of milk to 60."
MAX_SHOWN = 5
MAX_CARDS = 3


def key(name: str) -> str:
    """An item's name in one form: "Apples" and "apple", "Berries" and "berry" are one name."""

    name = " ".join(str(name).casefold().split())

    return re.sub(r"(?:ies|y)$", "i", name) if name.endswith(("ies", "y")) else name.removesuffix("s")


def status_text(user_id: str, list_ids: list[str]) -> tuple[str, list[str]]:
    """Where the budgets of these lists stand: (the sentences, the ids of the lists to show a card for)."""

    lists = {entry["id"]: entry for entry in tracker_lists.existing(user_id)}
    parts: list[str] = []
    shown: list[str] = []

    for list_id in dict.fromkeys(list_ids):
        if len(shown) < MAX_CARDS and (lists.get(list_id) or {}).get("budget"):
            card = tracker_budget.status(user_id, list_id)

            if card is not None:
                shown.append(card["list_id"])
                parts.append(tracker_budget.sentence(card))

    return " ".join(parts), shown


def _show(names: list[str]) -> str:
    more = f" and {len(names) - MAX_SHOWN} more" if len(names) > MAX_SHOWN else ""

    return ", ".join(names[:MAX_SHOWN]) + more


def apply(
    user_id: str, records: list[dict], done: bool, price: Decimal | None = None, unit: str | None = None,
) -> tuple[str, list[str]]:
    """Tick (or untick) the user's records. Returns the reply and the ids of the
    budgeted lists it touched (their cards are shown).

    `price` is what the user said the one record cost: it is saved first (with
    `unit` when the user gave one). Without a price, an item with no price on a
    list with a budget is not ticked: the reply asks what it cost instead, for
    the first such item."""

    lists = {entry["id"]: entry for entry in tracker_lists.existing(user_id)}
    ticked: list[str] = []
    touched: list[str] = []
    asking = None

    for record in records:
        entry = lists.get(record["list_id"]) or {}

        if record["list_id"] not in touched:
            touched.append(record["list_id"])

        if done and price is not None:
            tracker_repo.update_record(user_id, record["id"], amount=price, **({"unit": unit} if unit else {}))
        elif done and record["amount"] <= 0 and entry.get("budget"):
            asking = asking or record["category"]
            continue

        tracker_repo.set_done(user_id, record["id"], done)
        ticked.append(record["category"])

    parts = [f"{'Ticked off' if done else 'Unticked'}: {_show(ticked)}."] if ticked else []
    cards = []

    # Where the budget stands is told only when something was ticked: a question about a price needs no card
    for list_id in touched if ticked else []:
        if len(cards) < MAX_CARDS and (lists.get(list_id) or {}).get("budget"):
            card = tracker_budget.status(user_id, list_id)

            if card is not None:
                cards.append(card)
                parts.append(tracker_budget.sentence(card))

    if asking:
        parts.append(PRICE_QUESTION.format(name=asking))

    return " ".join(parts), [card["list_id"] for card in cards]
