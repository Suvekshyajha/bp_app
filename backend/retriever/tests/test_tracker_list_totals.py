"""A total asked for in chat covers only the lists the user named, and "them" means the lists named last."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

import tracker_lists
import tracker_parse
import tracker_repo
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import done_of, tracker  # noqa: F401
from test_tracker_service import fresh_database  # noqa: F401

DAY = date(2026, 12, 5)


def make(name, kind="spending", checklist=False):
    return tracker_lists.create_list(USER, name, kind, checklist=checklist)


def add(list_id, category, amount, unit="rs", user=USER):
    assert tracker_repo.save_record(user, str(uuid.uuid4()), Decimal(amount), unit, category, DAY, "m", "c", list_id=list_id)


def shop():
    groceries, lunch = make("Groceries"), make("Lunch")
    add(groceries["id"], "bread", "50")
    add(groceries["id"], "milk", "60")
    add(groceries["id"], "milk", "70")
    add(lunch["id"], "sushi", "500")
    add(tracker_lists.default_list(USER)["id"], "petrol", "400")

    return groceries, lunch


def say(message):
    return done_of(ask(message)).answer


# ---------- The pieces ----------

def test_a_message_names_every_list_in_it_in_the_order_said():
    make("Food")
    make("Food court")
    make("Groceries")

    names = [e["name"] for e in tracker_lists.find_all_in_text(USER, "total groceries and the food court")]

    assert names == ["Groceries", "Food court"]  # "Food court" is not also "Food"
    assert [e["name"] for e in tracker_lists.find_all_in_text(USER, "my food list")] == ["Food"]
    assert tracker_lists.find_all_in_text(USER, "hello") == []


def test_another_users_lists_are_never_found():
    make("Groceries")

    assert tracker_lists.find_all_in_text("someone-else", "total groceries") == []


def test_the_totals_of_several_lists_are_added_up_to_a_final_total():
    rows = lambda *items: [{"category": c, "unit": "rs", "total": Decimal(t), "count": n} for c, t, n in items]

    text = tracker_parse.lists_total_sentence(
        [("Groceries", rows(("bread", "50", 1), ("milk", "130", 2))), ("Lunch", rows(("sushi", "500", 1))), ("Empty", [])], "all time",
    )

    assert text == (
        "Your totals for Groceries and Lunch and Empty (all time):\n"
        "Groceries:\n- bread: 50 rs (1 record)\n- milk: 130 rs (2 records)\n"
        "Lunch:\n- sushi: 500 rs (1 record)\n"
        "Empty:\n- no records\n"
        "Final total: 680 rs (4 records)"
    )


def test_one_list_has_a_total_not_a_final_total():
    rows = [{"category": "bread", "unit": "rs", "total": Decimal("50"), "count": 1}]

    assert tracker_parse.lists_total_sentence([("Groceries", rows)], "all time").endswith("Total: 50 rs (1 record)")


@pytest.mark.parametrize("message, asks", [
    ("total the items in groceries and lunch and give final total", True),
    ("give total for them", True),
    ("give me the total of groceries", True),
    ("show me the total for both", True),
    ("what is the total for both", True),
    ("give me the keys", False),
    ("give me the total of 5 and 6", False),
    ("give me the sum of 2 and 3", False),
    ("tell me a story", False),
])
def test_the_ways_of_asking_for_a_total(message, asks):
    assert tracker_parse.asks_for_total(message) is asks


# ---------- In a chat ----------

def test_a_total_over_two_lists_shows_only_those_lists_and_a_final_total(tracker):  # noqa: F811
    shop()

    answer = say("total the items in groceries and lunch and give final total")

    assert answer.startswith("Your totals for Groceries and Lunch (all time):")
    assert "- bread: 50 rs (1 record)" in answer and "- milk: 130 rs (2 records)" in answer and "- sushi: 500 rs (1 record)" in answer
    assert "petrol" not in answer
    assert answer.endswith("Final total: 680 rs (4 records)")


def test_them_means_the_lists_named_last(tracker):  # noqa: F811
    shop()
    say("total the items in groceries and lunch")

    answer = say("give total for them")

    assert answer.startswith("Your totals for Groceries and Lunch") and "petrol" not in answer
    assert answer.endswith("Final total: 680 rs (4 records)")


def test_a_total_on_one_list_is_that_list_only(tracker):  # noqa: F811
    shop()

    answer = say("how much did I spend on groceries")

    assert answer.startswith("Your totals for Groceries (all time):") and "sushi" not in answer and "petrol" not in answer
    assert answer.endswith("Total: 180 rs (3 records)")


def test_a_total_that_names_no_list_is_still_over_everything(tracker):  # noqa: F811
    shop()

    answer = say("total spending")

    assert "petrol" in answer and "sushi" in answer


def test_a_total_on_two_lists_said_with_on_is_still_those_lists(tracker):  # noqa: F811
    shop()

    answer = say("how much did I spend on groceries and lunch")

    assert answer.startswith("Your totals for Groceries and Lunch") and "petrol" not in answer
    assert answer.endswith("Final total: 680 rs (4 records)")
