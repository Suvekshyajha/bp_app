"""Deleting (after a "yes") and ticking off from chat."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

import chat_actions
import journal_repo
import tracker_lists
import tracker_repo
import test_tracker_turn as tracker_turn
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import done_of, tracker  # noqa: F401

TODAY = tracker_turn.TODAY  # the day the `tracker` fixture pins the chat's "today" to


def record(category, amount="0", list_id=None):
    tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal(amount), "rs", category, TODAY, "m", "c", list_id=list_id)


@pytest.fixture
def data(tracker):  # noqa: F811
    groceries = tracker_lists.create_list(USER, "Groceries", "spending", True)
    record("milk", list_id=groceries["id"])
    record("eggs", list_id=groceries["id"])
    record("petrol", "400")

    for days in (0, 5):
        journal_repo.save_from_chat(USER, str(uuid.uuid4()), "t", f"Entry {days}", TODAY - timedelta(days=days), f"m{days}", "c")


def say(message):
    return done_of(ask(message)).answer


def lists():
    return [x["name"] for x in tracker_lists.all_lists(USER)]


def items():
    return sorted(r["category"] for r in tracker_repo.list_records(USER, None, None, None, 50)["items"])


def entries():
    return journal_repo.days_with_entries(USER, date(2000, 1, 1), TODAY)


@pytest.mark.parametrize("message, check", [
    ("delete my groceries list", lambda: lists() == ["Expenses"] and items() == ["petrol"]),
    ("clear my groceries list", lambda: lists() == ["Expenses", "Groceries"] and items() == ["petrol"]),
    ("delete all items from groceries", lambda: items() == ["petrol"]),
    ("remove milk from groceries", lambda: items() == ["eggs", "petrol"]),
    ("delete the petrol expense", lambda: items() == ["eggs", "milk"]),
    ("delete all my journal entries", lambda: entries() == []),
    ("delete my journal entry", lambda: entries() == [TODAY - timedelta(days=5)]),
])
def test_deleting_asks_first_and_happens_only_on_yes(data, message, check):
    before = (lists(), items(), entries())

    question = say(message)

    assert question.endswith(chat_actions.CONFIRM) and (lists(), items(), entries()) == before

    say("yes")

    assert check()


@pytest.mark.parametrize("answer", ["no", "ok", "thanks", "what is the weather"])
def test_anything_but_yes_keeps_everything(data, answer):
    say("delete my groceries list")
    say(answer)

    assert lists() == ["Expenses", "Groceries"] and len(items()) == 3


def test_yes_later_on_does_nothing(data):
    say("delete my groceries list")
    say("what is the weather")
    say("yes")

    assert "Groceries" in lists()


def test_if_the_data_changed_it_asks_again(data):
    say("delete all items from groceries")
    record("bread", list_id=next(x["id"] for x in tracker_lists.all_lists(USER) if x["name"] == "Groceries"))

    assert say("yes") == chat_actions.CHANGED and "bread" in items()


def done():
    return sorted(r["category"] for r in tracker_repo.list_records(USER, None, None, None, 50)["items"] if r["done"])


def test_items_are_ticked_and_unticked_at_once(data):
    say("mark milk as done")
    assert done() == ["milk"]

    say("untick milk")
    assert done() == []

    say("tick off milk and eggs in groceries")
    assert done() == ["eggs", "milk"]


@pytest.mark.parametrize("message", [
    "delete that from your memory", "remove the background from my photo", "clear my doubts", "mark my words",
    "how do I delete a list in python",
])
def test_other_talk_is_left_alone(data, message):
    assert say(message) == "ok" and len(items()) == 3


@pytest.mark.parametrize("message", ["delete the sugar record", "mark sugar as done", "delete my party list"])
def test_something_that_is_not_there_changes_nothing(data, message):
    assert say(message) != "" and len(items()) == 3 and len(lists()) == 2


@pytest.mark.parametrize("message", ["delete my expense", "delete my expenses", "delete groceries"])
def test_a_list_is_only_deleted_when_the_word_list_is_said(data, message):
    say(message)
    say("yes")

    assert lists() == ["Expenses", "Groceries"]


def test_the_last_expense_is_one_record(data):
    assert say("delete the last expense").startswith("Delete 1 record?")


def test_after_a_change_the_old_yes_deletes_nothing(data):
    say("delete all items from groceries")
    record("bread", list_id=next(x["id"] for x in tracker_lists.all_lists(USER) if x["name"] == "Groceries"))

    assert say("yes") == chat_actions.CHANGED and len(items()) == 4


@pytest.mark.parametrize("amount, shown", [("400", "400"), ("400.00", "400"), ("10.50", "10.5")])
def test_amounts_are_shown_whole(amount, shown):
    row = {"category": "x", "amount": Decimal(amount), "unit": "rs", "date": TODAY}

    assert f"x {shown} rs (" in chat_actions._label(row)


def test_one_of_two_records_of_a_name_is_found_by_its_price(tracker):  # noqa: F811
    made = tracker_lists.create_list(USER, "Groceries", "spending", True)
    record("milk", "60", list_id=made["id"])
    record("milk", "70", list_id=made["id"])

    question = chat_actions.reply(USER, "Delete milk priced 70", [], TODAY)

    assert question.endswith(chat_actions.CONFIRM) and "Delete 1 record?" in question and "milk 70" in question

    history = [{"role": "user", "content": "Delete milk priced 70"}, {"role": "assistant", "content": question}]
    assert chat_actions.reply(USER, "yes", history, TODAY) == "Deleted 1 record."

    left = sorted(r["amount"] for r in tracker_repo.list_records(USER, None, None, None, 50)["items"])
    assert left == [Decimal("60")]


def test_a_capital_in_the_category_does_not_hide_the_record_from_a_delete(tracker):  # noqa: F811
    made = tracker_lists.create_list(USER, "Groceries", "spending", True)
    record("Milk", "60", list_id=made["id"])

    assert "Delete 1 record?" in chat_actions.reply(USER, "remove milk from groceries", [], TODAY)
