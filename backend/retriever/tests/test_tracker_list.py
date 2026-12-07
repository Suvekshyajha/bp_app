"""A list of expenses in one message: every item is recorded, and what is missing is asked about."""

import tracker_parse
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_followup import said, want  # noqa: F401
from test_tracker_turn import TODAY, card_of, item, stored, tracker  # noqa: F401

LIST = "coffee 50 inr\nlunch 200 inr\ntaxi 120 inr"


def rows(card):
    return [(i["amount"], i["unit"], i["category"]) for i in card.items]


def test_a_list_gives_one_card_with_every_item_and_one_model_call(tracker):
    calls, reply = tracker
    want(reply, item("50", "inr", "coffee"), item("200", "inr", "lunch"), item("120", "inr", "taxi"))

    card = card_of(ask(LIST))

    assert rows(card) == [("50", "inr", "coffee"), ("200", "inr", "lunch"), ("120", "inr", "taxi")]
    assert len(calls) == 1 and calls[0]["message"] == LIST
    assert stored() == []


def test_a_list_of_many_items_is_one_card(tracker):
    calls, reply = tracker
    lines = [f"thing{n} {n + 1} inr" for n in range(12)]
    want(reply, *[item(str(n + 1), "inr", f"thing{n}") for n in range(12)])

    card = card_of(ask("\n".join(lines)))

    assert len(card.items) == 12


def test_more_than_twenty_items_keep_the_first_twenty(tracker):
    calls, reply = tracker
    lines = [f"thing{n} {n + 1} inr" for n in range(25)]
    want(reply, *[item(str(n + 1), "inr", f"thing{n}") for n in range(25)])

    assert len(card_of(ask("\n".join(lines))).items) == 20


def test_a_list_longer_than_a_short_message_still_reaches_the_tracker(tracker):
    calls, reply = tracker
    lines = [f"item number {n} costs {n + 10} inr for the whole family" for n in range(6)]
    want(reply, *[item(str(n + 10), "inr", "item") for n in range(6)])

    assert len(card_of(ask("\n".join(lines))).items) == 6 and len(calls) == 1


def test_text_with_one_number_on_several_lines_records_nothing(tracker):
    calls, reply = tracker
    want(reply)

    events = ask("my address\n12 Lake Road\nPokhara")

    assert card_of(events) is None and stored() == []


def test_items_without_a_unit_get_one_question_for_all_of_them(tracker):
    calls, reply = tracker
    want(reply, item("50", "", "coffee"), item("200", "inr", "lunch"), item("120", "", "taxi"))

    events = ask("coffee 50\nlunch 200 inr\ntaxi 120")

    assert card_of(events) is None and stored() == []
    assert tracker_parse.question_kind(said(events)) == "unit_all" and "2 amounts" in said(events)


def test_the_unit_answer_is_given_to_every_item_that_has_none(tracker):
    calls, reply = tracker
    want(reply, item("50", "", "coffee"), item("200", "km", "ride"), item("120", "", "taxi"))
    ask("coffee 50\nride 200 km\ntaxi 120")

    card = card_of(ask("inr"))

    assert calls[-1]["message"] == "coffee 50\nride 200 km\ntaxi 120, inr"
    assert rows(card) == [("50", "inr", "coffee"), ("200", "km", "ride"), ("120", "inr", "taxi")]


def test_no_unit_for_the_whole_list_keeps_them_without_one(tracker):
    calls, reply = tracker
    want(reply, item("50", "", "coffee"), item("120", "", "taxi"))
    ask("coffee 50\ntaxi 120")

    card = card_of(ask("no unit"))

    assert calls[-1]["message"] == "coffee 50\ntaxi 120"
    assert rows(card) == [("50", "", "coffee"), ("120", "", "taxi")]


def test_one_item_without_a_unit_is_asked_about_by_its_amount(tracker):
    calls, reply = tracker
    want(reply, item("450", "", "lunch"), item("5", "km", "ran"))
    first = ask("lunch 450\nran 5 km")
    assert tracker_parse.question_kind(said(first)) == "unit" and "450" in said(first)

    want(reply, item("450", "inr", "lunch"), item("5", "km", "ran"))
    card = card_of(ask("inr"))

    assert calls[-1]["message"] == "lunch 450\nran 5 km, the 450 is in inr"
    assert rows(card) == [("450", "inr", "lunch"), ("5", "km", "ran")]


def test_an_item_without_a_category_is_asked_about_before_anything_is_recorded(tracker):
    calls, reply = tracker
    want(reply, item("50", "inr", "coffee"), item("300", "inr", ""))

    events = ask("coffee 50 inr\n300 inr")

    assert said(events) == "What was the 300 for?" and card_of(events) is None and stored() == []

    want(reply, item("50", "inr", "coffee"), item("300", "inr", "taxi"))
    card = card_of(ask("taxi"))

    assert calls[-1]["message"] == "coffee 50 inr\n300 inr, the 300 was for taxi"
    assert rows(card) == [("50", "inr", "coffee"), ("300", "inr", "taxi")]


def test_several_incomplete_items_are_asked_one_after_the_other(tracker):
    calls, reply = tracker
    message = "50 inr\n120 inr\n200 inr lunch"
    want(reply, item("50", "inr", ""), item("120", "inr", ""), item("200", "inr", "lunch"))
    assert said(ask(message)) == "What was the 50 for?"

    want(reply, item("50", "inr", "coffee"), item("120", "inr", ""), item("200", "inr", "lunch"))
    assert said(ask("coffee")) == "What was the 120 for?"

    want(reply, item("50", "inr", "coffee"), item("120", "inr", "taxi"), item("200", "inr", "lunch"))
    card = card_of(ask("taxi"))

    assert [i["category"] for i in card.items] == ["coffee", "taxi", "lunch"]


def test_a_list_item_the_same_as_a_saved_one_is_left_out_of_the_card(tracker):
    from test_tracker_turn import keep

    keep("50", "coffee", TODAY, unit="inr")
    want(tracker[1], item("50", "inr", "coffee"), item("200", "inr", "lunch"))

    card = card_of(ask("coffee 50 inr\nlunch 200 inr"))

    assert [i["category"] for i in card.items] == ["lunch"]
