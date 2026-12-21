"""Scores how the message reader routes sample messages, using the real model.

    python evaluate_routes.py              # prints routing: X/Y and the misses
    python evaluate_routes.py --show       # also prints every sample
    python evaluate_routes.py --min 0.9    # exit 1 when the score is lower

Every message here is invented. Nothing is read from or saved to a database.
It uses your Groq quota, so it waits between samples (--delay, seconds).

It scores understand.read only (the intent the model picks). The code checks
that follow it (amounts in the user's words, cards, fixed replies) are not
part of this score. A miss may mean the expected value is wrong: look before
changing the prompt.
"""

import argparse
import asyncio
import sys
from datetime import date

import understand

TODAY = date(2026, 12, 21)  # a Monday

LISTS = [
    {"id": "l1", "name": "Expenses", "kind": "spending", "checklist": False},
    {"id": "l2", "name": "Groceries", "kind": "spending", "checklist": True},
    {"id": "l3", "name": "Gym", "kind": "workout", "checklist": False},
]
RECORDS = [
    {"category": "lunch", "unit": "rs", "list_id": "l1"},
    {"category": "milk", "unit": "rs", "list_id": "l2"},
    {"category": "bench press", "unit": "", "list_id": "l3"},
]

# (message, expected intent)
SAMPLES = [
    ("spent 450 on lunch", "add"),
    ("bought a coffe for 120 rs", "add"),
    ("coffee 120, taxi 300, snacks 80", "add"),
    ("did bench press 3x10 at 40 kg", "add"),
    ("paid 2000 for the internet yesterday", "add"),
    ("save in my journal that I finally finished the report today", "journal_add"),
    ("please note in my diary: the hike was tiring but fun", "journal_add"),
    ("update my journal entry: I also had momo", "journal_change"),
    ("change my journal entry from yesterday, the dentist moved to Friday", "journal_change"),
    ("what did I write in my journal last week?", "journal_question"),
    ("what have I been up to this month?", "journal_question"),
    ("change my lunch to 500", "change"),
    ("make the milk 60", "change"),
    ("delete milk from groceries list", "delete"),
    ("remove the coffee I added", "delete"),
    ("tick off milk in groceries list", "tick"),
    ("I bought milk and bread, tick them", "tick"),
    ("show my groceries list", "show"),
    ("show my lists", "show"),
    ("how much did I spend on lunch this month", "total"),
    ("what's my total for coffee this week", "total"),
    ("make a list called Movies", "new_list"),
    ("create a new checklist named Packing", "new_list"),
    ("I want to upload a pdf, can you read it", "upload"),
    ("here is my file, please take it", "upload"),
    ("paid 350 today", "ask_where"),
    ("had a great day, spent 600 and it was wonderful", "ask_where"),
    ("how do I kill a process on port 8000?", "chat"),
    ("what are the five stages of grief?", "chat"),
    ("I feel tired today", "chat"),
    ("summarize the document I chose", "chat"),
    ("tell me a short story about a dragon", "chat"),
    ("what is the capital of Peru?", "chat"),
    ("my budget is too high, I spent 300 on lunch", "chat"),
    ("change my password to 12345", "chat"),
    ("I went to the gym", "chat"),
    ("should my groceries budget be 8000?", "chat"),
    ("how do I remove a list?", "chat"),
    ("I love coffee but it costs a lot these days", "chat"),
    ("what should I save for retirement", "chat"),
]


def score(results: list[tuple[str, str, str | None]]) -> tuple[int, list[tuple[str, str, str | None]]]:
    """(how many are right, the rows that are not). No reading is a miss."""

    misses = [row for row in results if row[2] != row[1]]

    return len(results) - len(misses), misses


async def main(arguments) -> int:
    results = []

    for number, (message, expected) in enumerate(SAMPLES, start=1):
        if number > 1:
            await asyncio.sleep(arguments.delay)

        try:
            reading = await understand.read(message, [], LISTS, RECORDS, TODAY)
            got = reading.get("intent") if isinstance(reading, dict) else None
        except Exception as error:  # one failed sample is a miss, not a crash
            print(f"    ERROR: {type(error).__name__}")
            got = None

        results.append((message, expected, got))

        if arguments.show or got != expected:
            print(f"{number:2}. [{expected}] {message}" + ("" if got == expected else f"\n    got {got!r}"))

    right, misses = score(results)
    fraction = right / len(results)
    print(f"\nrouting: {right}/{len(results)} ({fraction:.0%})")

    for message, expected, got in misses:
        print(f"  miss: expected {expected!r}, got {got!r}: {message}")

    return 1 if fraction < arguments.min else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--show", action="store_true", help="print every sample")
    parser.add_argument("--delay", type=float, default=30.0)
    parser.add_argument("--min", type=float, default=0.85, help="lowest passing score, as a fraction")
    sys.exit(asyncio.run(main(parser.parse_args())))
