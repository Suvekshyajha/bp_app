"""The fixed texts about a budget: an amount as shown, and the one-line "where it stands".

The records service writes the sentence into a budget card; the chat uses the
same words for its replies. Code only, never model text.
"""

from decimal import Decimal


def money(amount: Decimal, unit: str) -> str:
    """"5,000" or "1,234.5 Rs", for the replies."""

    number = format(amount.normalize(), ",f")

    return f"{number} {unit}" if unit else number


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
