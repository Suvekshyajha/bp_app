"""Habits, books and measures through the chat turn: the card, the approval, and what the records service holds."""

import pytest

import llm
import tracker_lists
import tracker_repo
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_followup import said, want  # noqa: F401
from test_tracker_save import decide  # noqa: F401
from test_tracker_turn import card_of, item, tracker  # noqa: F401


@pytest.fixture
def no_model(tracker, monkeypatch):
    """The extractor: any call is a failure of the test, for the messages that must be read by code."""

    calls = tracker[0]

    async def extract(*args, **more):
        calls.append({"message": args[0]})
        return tracker[1]["items"]

    monkeypatch.setattr(llm, "extract_records", extract)

    return calls


def kept(list_id):
    return tracker_repo.list_records(USER, None, None, None, 50, list_id=list_id)["items"]


def test_a_habit_said_in_chat_is_a_card_read_by_code_and_saved_on_approval(no_model):
    habits = tracker_lists.create_list(USER, "Habits", "habit")

    card = card_of(ask("meditated in Habits"))

    assert [(i["amount"], i["unit"], i["category"], i["list_name"]) for i in card.items] == [("1", "", "meditated", "Habits")]
    assert no_model == []  # no model call
    assert kept(habits["id"]) == []  # nothing saved before approval

    decide(card.thread_id, [{"index": 0, "approve": True}])

    assert [(str(r["amount"]), r["category"]) for r in kept(habits["id"])] == [("1", "meditated")]


def test_a_habit_already_logged_today_is_said_not_proposed_again(no_model):
    habits = tracker_lists.create_list(USER, "Habits", "habit")
    first = card_of(ask("meditated in Habits"))
    decide(first.thread_id, [{"index": 0, "approve": True}])

    reply = said(ask("meditated in Habits"))

    assert "already logged" in reply and len(kept(habits["id"])) == 1


def test_a_finished_book_is_a_card_with_the_unit_book(no_model):
    books = tracker_lists.create_list(USER, "Books", "reading")

    card = card_of(ask("finished Dune in Books"))

    assert [(i["amount"], i["unit"], i["category"]) for i in card.items] == [("1", "book", "dune")]

    decide(card.thread_id, [{"index": 0, "approve": True}])

    assert len(kept(books["id"])) == 1


def test_a_number_said_for_a_habit_list_is_answered_with_how_to_log_there(no_model):
    tracker_lists.create_list(USER, "Habits", "habit")
    reply = said(ask("spent 50 in Habits"))

    assert 'Habits is a habit list' in reply and "meditated in Habits" in reply


def test_a_message_that_only_mentions_the_list_is_ordinary_chat(no_model):
    tracker_lists.create_list(USER, "Books", "reading")

    events = ask("I love books")

    assert card_of(events) is None
    assert no_model == []


def test_a_measure_list_named_in_the_message_takes_the_record(no_model, tracker):
    water = tracker_lists.create_list(USER, "Water", "total")
    want(tracker[1], item("500", "ml", "water"))

    card = card_of(ask("drank 500 ml water in Water"))

    assert [(i["amount"], i["unit"], i["category"], i["list_name"]) for i in card.items] == [("500", "ml", "water", "Water")]

    decide(card.thread_id, [{"index": 0, "approve": True}])

    assert [(str(r["amount"]), r["unit"]) for r in kept(water["id"])] == [("500", "ml")]


def test_a_measure_list_asks_for_the_unit_and_does_not_accept_no_unit(no_model, tracker):
    tracker_lists.create_list(USER, "Water", "total")
    want(tracker[1], item("500", "", "water"))

    first = ask("drank 500 water in Water")

    assert card_of(first) is None and "unit" in said(first).lower()

    again = ask("no unit")

    assert card_of(again) is None


def test_money_with_no_list_named_never_goes_to_a_measure_list(no_model, tracker):
    tracker_lists.create_list(USER, "Water", "total")
    tracker_lists.create_list(USER, "Sleep", "average")
    want(tracker[1], item("450", "inr", "lunch"))

    card = card_of(ask("Spent 450 inr on lunch"))

    assert {i["list_name"] for i in card.items} == {"Expenses"}


# ---------- totals tables and the reading model ----------

def test_the_listwise_table_leaves_out_habits_books_and_sleep_but_keeps_water(no_model):
    import uuid
    from datetime import date
    from decimal import Decimal

    day = date(2026, 12, 5)
    money = tracker_lists.default_list(USER)["id"]
    lists = {
        "habit": tracker_lists.create_list(USER, "Habits", "habit")["id"],
        "reading": tracker_lists.create_list(USER, "Books", "reading")["id"],
        "average": tracker_lists.create_list(USER, "Sleep", "average")["id"],
        "total": tracker_lists.create_list(USER, "Water", "total")["id"],
    }

    for list_id, amount, unit, category in [
        (money, "400", "rs", "petrol"), (lists["habit"], "1", "", "meditate"), (lists["reading"], "1", "book", "dune"),
        (lists["average"], "7", "hours", "sleep"), (lists["total"], "500", "ml", "water"),
    ]:
        assert tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal(amount), unit, category, day, "m", "c", list_id=list_id)

    table = said(ask("show my total listwise"))

    assert "| Expenses |" in table and "| Water |" in table
    for left_out in ("Habits", "Books", "Sleep"):
        assert f"| {left_out} |" not in table


def test_a_list_named_in_the_question_is_shown_even_when_it_is_an_average(no_model):
    import uuid
    from datetime import date
    from decimal import Decimal

    sleep = tracker_lists.create_list(USER, "Sleep", "average")
    tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal("7"), "hours", "sleep", date(2026, 12, 5), "m", "c", list_id=sleep["id"])

    assert "Sleep" in said(ask("show my total in sleep listwise"))
