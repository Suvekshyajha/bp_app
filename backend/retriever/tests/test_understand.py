"""The model reads each message first and decides what it is for; code checks
what it returns, and the rules take over when it is unavailable."""

import json
from datetime import date
from decimal import Decimal

import pytest

import journal_dates
import journal_repo
import tracker_lists
import tracker_repo
import understand
from test_fact_approval import CHAT, USER, ask, proposed, resolve  # noqa: F401
from test_tracker_turn import card_of, done_of, keep, stored, text_of

TODAY = date(2026, 12, 10)


@pytest.fixture
def ai(proposed, rewriter, monkeypatch):  # noqa: F811
    """Sets what the reading model answers."""

    proposed.clear()
    monkeypatch.setattr(understand, "ENABLED", True)
    monkeypatch.setattr(journal_dates, "local_today", lambda zone="", now=None: TODAY)

    def reply(intent, **fields):
        rewriter.reply = json.dumps({"intent": intent, **fields})

    reply.model = rewriter
    return reply


def record(item="", amount="", unit="", **more):
    return {"item": item, "amount": amount, "unit": unit, **more}


def rows(events):
    return [(i["category"], i["amount"], i["unit"], i["list_name"], i["date"]) for i in card_of(events).items]


@pytest.mark.parametrize("message, item, amount", [
    ("lunch was fifty", "lunch", "50"),
    ("petrol five hundred", "petrol", "500"),
    ("grocries ma milk 80 halnu", "milk", "80"),
])
def test_loose_wording_gives_a_card(ai, message, item, amount):
    ai("add", records=[record(item, amount, "inr")])

    events = ask(message)

    assert rows(events) == [(item, amount, "inr", "Expenses", "2026-12-10")]
    assert stored() == []


def test_a_unit_is_taken_from_the_users_own_history(ai):
    keep("150", "momo", TODAY, unit="npr", chat="old")
    ai("add", records=[record("momo", "200")])

    assert rows(ask("momo 200"))[0][2] == "npr"


def test_with_no_history_the_unit_is_asked(ai):
    ai("add", records=[record("momo", "200")])

    events = ask("momo 200")

    assert card_of(events) is None
    assert text_of(events).startswith("What unit is the 200 in?")


def test_the_model_cannot_invent_an_amount(ai):
    ai("add", records=[record("lunch", "450", "inr")])

    events = ask("had lunch, add it to my expenses")

    assert card_of(events) is None
    assert text_of(events) == "How much was the lunch?"


def test_the_answer_to_a_follow_up_completes_the_record(ai):
    ai("add", records=[record("lunch", "", "inr")])
    ask("had lunch, add it to my expenses")
    ai("add", records=[record("lunch", "300", "inr")])

    events = ask("three hundred")

    assert rows(events)[0][:3] == ("lunch", "300", "inr")
    sent = json.loads(ai.model.calls[-1]["messages"][-1]["content"])
    assert sent["earlier"] == [
        {"user": "had lunch, add it to my expenses", "app": "How much was the lunch?"}
    ]


def test_an_amount_from_before_the_follow_up_still_counts(ai):
    ai("add", records=[record("", "300", "inr")])
    assert text_of(ask("gave 300 inr")) == "What was the 300 for?"
    ai("add", records=[record("coffee", "300", "inr")])

    assert rows(ask("coffee"))[0][:2] == ("coffee", "300")


def test_half_an_hour_of_jogging_is_thirty_minutes_in_the_workout_list(ai):
    tracker_lists.all_lists(USER)
    tracker_lists.create_list(USER, "Gym", "workout")
    ai("add", records=[record("jogging", minutes="30")])

    events = ask("did some jogging for half an hour")

    item = card_of(events).items[0]
    assert (item["category"], item["list_name"], item["minutes"]) == ("jogging", "Gym", 30)


def test_a_named_checklist_takes_items_with_no_price(ai):
    tracker_lists.all_lists(USER)
    tracker_lists.create_list(USER, "Shopping", "spending", True)
    ai("add", records=[record("milk", list="shopping"), record("eggs", list="shopping")])

    events = ask("milk n eggs for the shoping")

    assert [r[:4] for r in rows(events)] == [("milk", "0", "", "Shopping"), ("eggs", "0", "", "Shopping")]


def test_a_date_the_model_gives_is_checked(ai):
    ai("add", records=[record("tea", "20", "inr", date="2031-01-01")])

    assert rows(ask("tea 20 inr"))[0][4] == "2026-12-10"


def test_a_journal_entry_is_offered_and_saved_on_approval(ai):
    ai("journal_add", journal={"title": "Hike", "text": "Went hiking.", "when": "yesterday"})

    events = ask("jot this in jurnal went hiking yesterday")

    item = card_of(events).items[0]
    assert (item["kind"], item["title"], item["text"], item["date"]) == (
        "journal", "Hike", "Went hiking.", "2026-12-09")
    assert journal_repo.list_entries(USER, "", None, None, 5)["items"] == []

    resolve(card_of(events).thread_id, [{"index": 0, "approve": True}])

    assert len(journal_repo.list_entries(USER, "", None, None, 5)["items"]) == 1


def test_a_loosely_worded_journal_question_goes_to_the_journal(ai):
    ai("journal_question", topic="", **{"from": "2026-12-01", "to": "2026-12-10"})

    events = ask("whats been going on with me lately")

    assert "journal entries" in done_of(events).answer


def test_unsure_where_to_save_asks(ai):
    ai("ask_where")

    assert text_of(ask("ran into an old friend 5")) == understand.WHERE


def test_chat_stays_chat_and_the_rules_do_not_override(ai):
    ai("chat")

    events = ask("my room is 12 by 14")

    assert card_of(events) is None and done_of(events).answer == "ok"


def test_a_command_is_run_by_the_existing_code(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("total", command="how much did I spend on tea")

    assert "80 inr" in text_of(ask("tea ka kharcha kitna"))


def test_a_command_with_a_number_the_user_did_not_say_is_dropped(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("change", command="change my tea to 900")

    events = ask("the tea thing is wrong")

    assert card_of(events) is None and stored()[0]["amount"] == Decimal("80")


def test_a_deletion_is_only_suggested(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("delete", command="delete my tea record")

    assert text_of(ask("get rid of that tea one")) == 'To do that, send: "delete my tea record"'
    assert len(stored()) == 1


def test_yes_to_a_deletion_is_handled_by_code_without_the_model(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("delete", command="delete my tea record")
    ask("delete my tea record")
    before = len(ai.model.calls)

    ask("yes")

    assert stored() == [] and len(ai.model.calls) == before


def test_a_file_in_a_message_is_pointed_to_upload(ai):
    ai("upload")

    assert text_of(ask("take in my report pdf")) == understand.UPLOAD


@pytest.mark.parametrize("broken", ["error", "garbage"])
def test_an_unavailable_model_falls_back_to_the_rules(ai, broken):
    if broken == "error":
        ai.model.error = RuntimeError("down")
    else:
        ai.model.reply = "sure!"

    assert "Delete the list" not in text_of(ask("make a list called Trip, checklist"))
    assert any(e["name"] == "Trip" for e in tracker_lists.all_lists(USER))


def test_reading_a_chat_message_does_not_create_the_default_list(ai):
    ai("chat")

    ask("hello there")

    assert tracker_lists.existing(USER) == []
