"""Follow-up questions complete a record, and an older record can be changed from chat."""

from datetime import date
from decimal import Decimal

import pytest

import tracker_parse
import tracker_repo
import turn
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import TODAY, card_of, done_of, item, keep, stored, tracker  # noqa: F401
from test_tracker_save import decide  # noqa: F401


def said(events):
    return done_of(events).answer


def want(tracker_reply, *items):
    tracker_reply["items"] = list(items)


def change(amount="", unit="", category="", cat="lunch", days=""):
    return {
        "amount": amount, "unit": unit, "category": category, "date_words": "",
        "target_category": cat, "target_date_words": days,
    }


# ---------- The unit question ----------

def test_a_missing_unit_is_asked_about_and_nothing_is_saved(tracker):
    calls, reply = tracker
    want(reply, item("450", "", "lunch"))

    events = ask("Spent 450 on lunch")

    assert card_of(events) is None and stored() == []
    assert tracker_parse.question_kind(said(events)) == "unit" and "450" in said(events)


def test_the_answer_is_joined_to_the_message_and_completes_the_record(tracker):
    calls, reply = tracker
    want(reply, item("450", "", "lunch"))
    ask("Spent 450 on lunch")
    want(reply, item("450", "inr", "lunch"))

    events = ask("inr")

    assert calls[-1]["message"] == "Spent 450 on lunch, the 450 is in inr"
    card = card_of(events)
    assert [(i["amount"], i["unit"], i["category"], i["op"]) for i in card.items] == [("450", "inr", "lunch", "add")]
    assert stored() == []


@pytest.mark.parametrize("answer", ["no unit", "None", "skip", "-"])
def test_saying_no_unit_keeps_the_record_without_one(tracker, answer):
    calls, reply = tracker
    want(reply, item("450", "", "lunch"))
    ask("Spent 450 on lunch")

    events = ask(answer)

    assert calls[-1]["message"] == "Spent 450 on lunch"  # the answer is not part of the record text
    assert [(i["amount"], i["unit"]) for i in card_of(events).items] == [("450", "")]


def test_a_missing_category_then_a_missing_unit_are_asked_one_after_the_other(tracker):
    calls, reply = tracker
    want(reply, item("450", "", ""))
    assert tracker_parse.question_kind(said(ask("Spent 450"))) == "category"

    want(reply, item("450", "", "lunch"))
    second = ask("lunch")
    assert calls[-1]["message"] == "Spent 450, the 450 was for lunch"
    assert tracker_parse.question_kind(said(second)) == "unit"

    third = ask("no unit")
    assert calls[-1]["message"] == "Spent 450, the 450 was for lunch"
    assert [(i["amount"], i["category"], i["unit"]) for i in card_of(third).items] == [("450", "lunch", "")]


def test_an_answer_that_is_a_question_or_long_is_not_joined(tracker):
    calls, reply = tracker
    want(reply, item("450", "", "lunch"))
    ask("Spent 450 on lunch")
    asked = len(calls)

    ask("what is the capital of France?")
    ask("actually I paid for it at the mall with my friends after the long meeting ended today")

    assert len(calls) == asked


def test_an_answer_is_joined_only_to_one_of_our_own_questions(tracker):
    calls, reply = tracker
    ask("hello there")
    ask("inr")

    assert calls == []


def test_an_answer_that_gives_no_record_continues_as_ordinary_chat(tracker):
    calls, reply = tracker
    want(reply, item("450", "", "lunch"))
    ask("Spent 450 on lunch")
    want(reply)

    events = ask("hmm")

    assert card_of(events) is None and tracker_parse.question_kind(said(events)) is None


# ---------- Changing an older record ----------

def test_changing_a_record_by_its_category_proposes_an_update(tracker):
    calls, reply = tracker
    keep("450", "lunch", date(2026, 12, 9))
    want(reply, change("500"))

    card = card_of(ask("change my lunch to 500"))

    assert [(i["op"], i["amount"], i["category"], i["date"]) for i in card.items] == [("update", "500", "lunch", "2026-12-09")]
    assert card.items[0]["previous"] == "450 lunch on 2026-12-09"
    assert [r["amount"] for r in stored()] == [Decimal("450")]


def test_a_change_keeps_the_fields_the_user_did_not_mention(tracker):
    keep("5", "ran", date(2026, 12, 8), unit="km")
    tracker[1]["items"] = [change("6", cat="ran")]

    card = card_of(ask("change my ran to 6"))

    assert [(i["amount"], i["unit"], i["date"]) for i in card.items] == [("6", "km", "2026-12-08")]


def test_when_several_records_fit_the_chat_lists_them_and_asks_which(tracker):
    calls, reply = tracker
    keep("450", "lunch", date(2026, 12, 9))
    keep("300", "lunch", date(2026, 12, 5))
    want(reply, change("500"))

    events = ask("change my lunch to 500")

    assert card_of(events) is None
    text = said(events)
    assert tracker_parse.question_kind(text) == "which"
    assert "450 lunch on 2026-12-09" in text and "300 lunch on 2026-12-05" in text


def test_the_answer_to_which_one_picks_the_record(tracker):
    calls, reply = tracker
    keep("450", "lunch", date(2026, 12, 9))
    keep("300", "lunch", date(2026, 12, 5))
    want(reply, change("500"))
    ask("change my lunch to 500")
    want(reply, change("500", days="yesterday"))

    card = card_of(ask("yesterday"))

    assert calls[-1]["message"] == "change my lunch to 500, yesterday"
    assert [(i["op"], i["previous"], i["amount"]) for i in card.items] == [("update", "450 lunch on 2026-12-09", "500")]


def test_a_change_for_a_day_with_no_such_record_says_so(tracker):
    keep("300", "lunch", date(2026, 12, 5))
    want(tracker[1], change("500", days="yesterday"))

    events = ask("change my lunch from yesterday to 500")

    assert card_of(events) is None
    assert said(events) == "I could not find a lunch record on 2026-12-09. Nothing was changed."


def test_another_users_records_are_never_found(tracker):
    tracker_repo.save_record("u2", "other-1", Decimal("450"), "", "lunch", date(2026, 12, 9), "m", "c")
    keep("300", "dinner", date(2026, 12, 5))
    want(tracker[1], change("500", cat="lunch"))

    events = ask("change my lunch to 500")

    assert card_of(events) is None  # "lunch" is not one of this user's categories: ordinary chat
    assert tracker[0] == []


def test_a_change_request_naming_no_known_category_is_ordinary_chat(tracker):
    keep("450", "lunch", date(2026, 12, 9))

    events = ask("change my password to 12345")

    assert card_of(events) is None and tracker[0] == []


def test_a_change_with_nothing_stated_asks_what_it_should_become(tracker):
    keep("450", "lunch", date(2026, 12, 9))
    want(tracker[1], change())

    events = ask("change my lunch")

    assert tracker_parse.question_kind(said(events)) == "what" and "lunch" in said(events)


def test_the_answer_to_what_should_it_become_completes_the_change(tracker):
    calls, reply = tracker
    keep("450", "lunch", date(2026, 12, 9))
    want(reply, change())
    ask("change my lunch")
    want(reply, change("500"))

    card = card_of(ask("500"))

    assert calls[-1]["message"] == "change my lunch, 500"
    assert [(i["op"], i["amount"]) for i in card.items] == [("update", "500")]


def test_a_change_that_names_no_record_asks_which(tracker):
    keep("450", "lunch", date(2026, 12, 9))
    want(tracker[1], {"amount": "500", "unit": "", "category": "", "date_words": ""})

    events = ask("change my lunch")

    assert tracker_parse.question_kind(said(events)) in ("target", "what")


def test_approving_a_change_updates_that_record_and_adds_none(tracker):
    keep("450", "lunch", date(2026, 12, 9))
    want(tracker[1], change("500"))
    card = card_of(ask("change my lunch to 500"))

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 1
    assert [(r["amount"], r["category"], r["date"]) for r in stored()] == [(Decimal("500"), "lunch", date(2026, 12, 9))]
