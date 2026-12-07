"""Logging, totalling and correcting number records in a chat turn."""

from datetime import date
from decimal import Decimal

import pytest

import journal_dates
import llm
import tracker_parse
import tracker_repo
import turn
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401

TODAY = date(2026, 12, 10)  # a Thursday


def item(amount="", unit="", category="", words=""):
    return {"amount": amount, "unit": unit, "category": category, "date_words": words}


@pytest.fixture
def tracker(proposed, monkeypatch):  # noqa: F811
    """What the model would copy out of the message; and the calls it got."""

    proposed.clear()
    calls = []
    reply = {"items": []}

    async def extract(message, categories, last):
        calls.append({"message": message, "categories": list(categories), "last": last})

        if isinstance(reply["items"], Exception):
            raise reply["items"]

        return reply["items"]

    monkeypatch.setattr(llm, "extract_records", extract)
    monkeypatch.setattr(journal_dates, "local_today", lambda zone="", now=None: TODAY)

    return calls, reply


def text_of(events):
    return "".join(e.text for e in events if isinstance(e, turn.Token))


def card_of(events):
    return next((e for e in events if isinstance(e, turn.FactsProposed)), None)


def done_of(events):
    return next(e for e in events if isinstance(e, turn.Done))


def stored():
    return tracker_repo.list_records(USER, None, None, None, 50)["items"]


def keep(amount, category, day, unit="", chat=CHAT, n=[0]):
    n[0] += 1
    tracker_repo.save_record(USER, f"rec-{n[0]}-{category}", Decimal(amount), unit, category, day, "m", chat)


def test_ordinary_chat_never_reaches_the_tracker_or_the_model(tracker):
    calls, _ = tracker

    events = ask("I am vegetarian")

    assert calls == []
    assert done_of(events).answer == "ok"


def test_a_number_with_no_record_in_it_continues_as_ordinary_chat(tracker):
    calls, reply = tracker
    reply["items"] = []

    events = ask("my room is 12 by 14")

    assert len(calls) == 1
    assert done_of(events).answer == "ok" and card_of(events) is None
    assert stored() == []


def test_a_failed_extraction_continues_as_ordinary_chat_and_saves_nothing(tracker):
    _, reply = tracker
    reply["items"] = RuntimeError("model down")

    events = ask("Spent 450 on lunch")

    assert done_of(events).answer == "ok" and card_of(events) is None
    assert stored() == []


def test_spent_450_asks_one_short_question_and_saves_nothing(tracker):
    _, reply = tracker
    reply["items"] = [item("450", "", "")]

    events = ask("spent 450")

    assert text_of(events) == tracker_parse.question_for({"field": "category", "amount": "450"})
    assert text_of(events) == "What was the 450 for?"
    assert done_of(events).answer == text_of(events)
    assert card_of(events) is None and stored() == [] and threads() == []


def test_a_full_log_shows_a_card_with_exactly_the_said_values_and_saves_nothing_yet(tracker):
    calls, reply = tracker
    reply["items"] = [item("450", "inr", "lunch")]

    events = ask("Spent 450 inr on lunch")

    assert text_of(events) == tracker_parse.card_intro(1)
    card = card_of(events)
    assert [(i["index"], i["kind"], i["op"], i["amount"], i["unit"], i["category"], i["date"], i["date_assumed"])
            for i in card.items] == [(0, "record", "add", "450", "inr", "lunch", "2026-12-10", True)]
    assert stored() == []
    assert threads() == [card.thread_id]
    assert len(calls) == 1


def test_ran_and_spent_gives_two_card_items(tracker):
    _, reply = tracker
    reply["items"] = [item("5", "km", "ran"), item("300", "inr", "coffee")]

    card = card_of(ask("Ran 5 km and spent 300 inr on coffee"))

    assert [(i["index"], i["amount"], i["unit"], i["category"]) for i in card.items] == [
        (0, "5", "km", "ran"), (1, "300", "inr", "coffee"),
    ]


def test_how_much_on_food_this_week_is_added_by_code_without_the_model(tracker):
    calls, _ = tracker
    keep("450", "food", date(2026, 12, 8))
    keep("150.50", "food", date(2026, 12, 9))
    keep("999", "food", date(2026, 12, 1))   # before this week
    keep("5", "ran", date(2026, 12, 9), "km")

    events = ask("How much did I spend on food this week?")

    assert calls == []
    assert text_of(events) == tracker_parse.total_sentence(
        [{"category": "food", "unit": "", "total": Decimal("600.50"), "count": 2}], "food this week",
    )
    assert "600.5 (2 records)" in text_of(events)
    assert card_of(events) is None


def test_a_total_for_something_never_logged_says_there_is_nothing(tracker):
    keep("450", "food", date(2026, 12, 8))

    events = ask("how much did I spend on gym this week")

    assert text_of(events) == "No records found for gym this week."


def test_a_correction_proposes_an_update_of_the_latest_record_not_a_new_one(tracker):
    calls, reply = tracker
    keep("450", "lunch", date(2026, 12, 9))
    reply["items"] = [item("350")]

    events = ask("Sorry, it was 350")

    card = card_of(events)
    assert [(i["op"], i["amount"], i["category"], i["date"], i["date_assumed"]) for i in card.items] == [
        ("update", "350", "lunch", "2026-12-09", False),
    ]
    assert "450" in card.items[0]["previous"] and "lunch" in card.items[0]["previous"]
    assert calls[0]["last"]["amount"] == Decimal("450")
    assert [r["amount"] for r in stored()] == [Decimal("450")]  # nothing changed until approval


def test_a_correction_with_nothing_to_correct_saves_nothing_and_does_not_call_the_model(tracker):
    calls, _ = tracker
    keep("450", "lunch", date(2026, 12, 9), chat="another-chat")

    events = ask("Sorry, it was 350")

    assert text_of(events) == tracker_parse.nothing_to_correct()
    assert card_of(events) is None and calls == []
    assert [r["amount"] for r in stored()] == [Decimal("450")]


def test_the_same_values_within_ten_minutes_say_already_saved(tracker):
    _, reply = tracker
    keep("450", "lunch", TODAY, unit="inr")
    reply["items"] = [item("450", "inr", "lunch")]

    events = ask("Spent 450 inr on lunch")

    assert text_of(events).startswith("That looks like a repeat")
    assert card_of(events) is None
    assert len(stored()) == 1


def test_a_log_with_one_repeat_and_one_new_item_proposes_only_the_new_one(tracker):
    _, reply = tracker
    keep("450", "lunch", TODAY, unit="inr")
    reply["items"] = [item("450", "inr", "lunch"), item("300", "inr", "coffee")]

    card = card_of(ask("Spent 450 inr on lunch and 300 inr on coffee"))

    assert [i["category"] for i in card.items] == ["coffee"]
