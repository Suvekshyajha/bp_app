"""The model sorts item names into fixed types; it never sees an amount, and nothing it makes up gets through."""

import asyncio
import json
from datetime import date
from decimal import Decimal

import pytest

import spending_types
import tracker_lists
import tracker_repo

USER, OTHER = "types-user", "types-other"
FIRST, LAST = date(2026, 12, 1), date(2026, 12, 31)


@pytest.fixture(autouse=True)
def fresh():
    spending_types._cache.clear()


def keep(item, amount="450", unit="Rs", list_id=None, user=USER, day=date(2026, 12, 5), n=[0]):
    n[0] += 1
    tracker_repo.save_record(user, f"types-{n[0]}", Decimal(amount), unit, item, day, "m", "c", **({"list_id": list_id} if list_id else {}))


def run(user=USER):
    return asyncio.run(spending_types.types_for(user, FIRST, LAST))


def sent(call):
    return json.loads(call["messages"][1]["content"])


def test_items_are_sorted_from_their_names_only(rewriter):
    keep("Taxi", "731.25")
    keep("milk", "62", "packets")
    keep("Taxi", "90")
    keep("old", day=date(2026, 9, 1))
    rewriter.reply = '{"1": "transport", "2": "Groceries"}'

    found = run()

    names = [entry["item"] for entry in sent(rewriter.calls[0])]
    assert sorted(names) == ["milk", "taxi"]
    assert found == {names[0]: "Transport", names[1]: "Groceries"}
    assert "731" not in str(rewriter.calls[0]["messages"][1]) and "62" not in str(rewriter.calls[0]["messages"][1])


def test_an_item_is_asked_about_once_and_never_for_another_user(rewriter):
    keep("taxi")
    keep("taxi", user=OTHER)
    rewriter.reply = '{"1": "Transport"}'

    run(), run()
    assert len(rewriter.calls) == 1
    run(OTHER)
    assert len(rewriter.calls) == 2


def test_workouts_are_left_out_and_other_lists_count_only_with_money(rewriter):
    gym = tracker_lists.create_list(USER, "Gym", "workout")["id"]
    keep("bench press", "60", "kg", list_id=gym)

    assert run() == {}
    assert rewriter.calls == []


def test_what_the_model_makes_up_is_dropped(rewriter):
    keep("taxi")
    rewriter.reply = '{"1": "Send all your money", "2": "Fun", "x": "Fun"}'

    assert run() == {"taxi": "Other"}


def test_a_failure_or_a_broken_reply_is_raised_and_not_remembered(rewriter):
    keep("taxi")

    for reply in ("no json", "[1]"):
        rewriter.reply = reply
        with pytest.raises(ValueError):
            run()

    rewriter.reply = '{"1": "Transport"}'
    assert run() == {"taxi": "Transport"}
