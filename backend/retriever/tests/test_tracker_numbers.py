"""Amounts the user wrote in words or with a size word: "four hundred", "fifty", "1.2k", "2 lakh"."""

from decimal import Decimal

import pytest

import tracker_parse as parse
import tracker_workout
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_followup import said, want  # noqa: F401
from test_tracker_turn import TODAY, card_of, item, stored, tracker  # noqa: F401


def values(message):
    return parse.numbers_in(message)


# ---------- Reading the numbers in a message ----------

@pytest.mark.parametrize("message, expected", [
    ("spent four hundred on lunch", {400}),
    ("paid fifty", {50}),
    ("a coffee for twenty-five", {25}),
    ("rent was twelve thousand", {12000}),
    ("two thousand five hundred for the phone", {2500}),
    ("one hundred and fifty rupees", {150}),
    ("a hundred for the taxi", {100}),
    ("fifteen hundred for the bike", {1500}),
    ("three lakh for the car", {300000}),
    ("two crore", {20000000}),
    ("one million", {1000000}),
    ("spent 1.2k on shoes", {1200}),
    ("spent 2k", {2000}),
    ("paid 2 lakh", {200000}),
    ("paid 1.5 thousand", {1500}),
    ("paid 3 crore", {30000000}),
    ("spent 450 on lunch", {450}),
    ("spent 1,200 on shoes", {1200}),
])
def test_numbers_written_in_words_or_with_a_size_word_are_read(message, expected):
    assert values(message) == {Decimal(e) for e in expected}


def test_a_decimal_with_a_size_word_keeps_its_cents():
    assert values("spent 1.25k") == {Decimal("1250")}
    assert values("spent 0.5 lakh") == {Decimal("50000")}


@pytest.mark.parametrize("message", [
    "bought one two three",          # not a number: separate words
    "five twenty",                   # not a number
    "twenty fifteen",
    "the king and the queen",
    "a lunch",
    "one of my friends",             # still read as 1, but nothing else
])
def test_words_that_are_not_one_number_are_not_joined(message):
    for found in values(message):
        assert found in {Decimal(1), Decimal(5), Decimal(20), Decimal(15), Decimal(2), Decimal(3)}
    assert Decimal(23) not in values("one two three") and Decimal(25) not in values("five twenty")


def test_an_activity_k_is_a_distance_not_a_thousand():
    """"ran 5k" is 5 km: the number is never turned into 5000."""

    for message in ("ran 5k", "I did a 10k run", "walked 3k this morning", "cycled 2.5k", "swam 1.5k"):
        assert not any(v >= 1000 for v in values(message)), message


def test_a_size_word_in_money_talk_is_still_read():
    assert Decimal(5000) in values("paid 5k for rent")
    assert Decimal(5000) in values("bought a phone for 5k")


def test_other_size_words_are_never_taken_as_the_bare_number():
    assert Decimal(5) not in values("spent 5k") and Decimal(5) not in values("paid 5 lakh")


def test_too_large_a_number_is_ignored():
    assert values("two thousand million") == set() or all(v <= parse.MAX_AMOUNT for v in values("two thousand million"))
    assert all(v <= parse.MAX_AMOUNT for v in values("spent 9999999 crore"))


# ---------- The amount the model copied ----------

@pytest.mark.parametrize("copied, message, written", [
    ("400", "spent four hundred on lunch", "400"),
    ("four hundred", "spent four hundred on lunch", "400"),
    ("1200", "spent 1.2k on shoes", "1200"),
    ("1.2k", "spent 1.2k on shoes", "1200"),
    ("450", "spent 450 on lunch", "450"),
    ("Rs 450", "spent Rs 450 on lunch", "Rs 450"),
])
def test_the_copied_amount_is_used_when_it_is_in_the_users_words(copied, message, written):
    assert parse._written_amount({"amount": copied}, message) == written


@pytest.mark.parametrize("copied, message", [
    ("500", "spent four hundred on lunch"),     # not what was said
    ("five hundred", "spent four hundred on lunch"),
    ("400", "ran 5k"),
    ("5000", "ran 5k"),                         # an activity k is never a thousand
    ("", "spent four hundred on lunch"),
    ("lots", "spent four hundred on lunch"),
])
def test_an_amount_that_was_not_said_is_never_used(copied, message):
    assert parse._written_amount({"amount": copied}, message) == ""


def test_grounding_turns_the_words_into_the_saved_amount():
    records, missing = parse.ground([item("four hundred", "", "lunch")], "I spent four hundred on lunch", TODAY, need_unit=False)

    assert missing == [] and records[0]["amount"] == Decimal("400")


def test_a_size_word_amount_is_saved_as_a_plain_number():
    records, _ = parse.ground([item("1.2k", "inr", "shoes")], "bought shoes for 1.2k inr", TODAY)

    assert records[0]["amount"] == Decimal("1200")


def test_a_correction_in_words_changes_the_amount():
    changes = parse.ground_correction(item("three hundred fifty"), "sorry, it was three hundred fifty", TODAY)

    assert changes == {"amount": Decimal("350")}


# ---------- When a message reaches the tracker ----------

@pytest.mark.parametrize("message", [
    "I spent four hundred on lunch",
    "bought a bag for twelve thousand",
    "paid fifty for coffee",
    "ran five km this morning",
    "walked for thirty minutes",
    "did three sets of ten",
    "I paid two lakh for the bike",
])
def test_a_short_statement_with_a_number_word_and_a_cue_reaches_the_tracker(message):
    assert parse.looks_like_log(message)


@pytest.mark.parametrize("message", [
    "I have two cats",
    "tell me ten facts about space",
    "one of my friends called",
    "what is fifty percent of two hundred?",
    "how much did I spend? maybe four hundred",
    "hello there",
    "I spent four hundred on lunch?",
])
def test_ordinary_talk_with_a_number_word_never_does(message):
    assert not parse.looks_like_log(message)


def test_a_statement_with_digits_still_reaches_the_tracker_without_a_cue():
    assert parse.looks_like_log("milk 60")


def test_a_long_message_with_a_number_word_does_not_reach_the_tracker():
    assert not parse.looks_like_log("I spent four hundred on lunch " + "and then we talked about the weather " * 8)


# ---------- In chat ----------

def test_a_spoken_amount_in_chat_gives_a_card_with_the_number(tracker):
    calls, reply = tracker
    want(reply, item("four hundred", "inr", "lunch"))

    card = card_of(ask("I spent four hundred inr on lunch"))

    assert [(i["amount"], i["unit"], i["category"]) for i in card.items] == [("400", "inr", "lunch")]
    assert len(calls) == 1 and stored() == []


def test_a_size_word_amount_in_chat_gives_a_card_with_the_number(tracker):
    calls, reply = tracker
    want(reply, item("1200", "inr", "shoes"))

    card = card_of(ask("bought shoes for 1.2k inr"))

    assert [(i["amount"], i["category"]) for i in card.items] == [("1200", "shoes")]


def test_a_number_the_model_made_up_is_asked_about(tracker):
    calls, reply = tracker
    want(reply, item("500", "inr", "lunch"))

    events = ask("I spent four hundred inr on lunch")

    assert card_of(events) is None and stored() == []
    assert said(events) == "How much was it?"


def test_a_spoken_amount_with_no_unit_gets_the_unit_question_naming_the_number(tracker):
    calls, reply = tracker
    want(reply, item("fifty", "", "coffee"))

    events = ask("paid fifty for coffee")

    assert card_of(events) is None
    assert said(events).startswith("What unit is the 50 in?")


def test_ran_5k_is_not_logged_as_five_thousand(tracker):
    calls, reply = tracker
    want(reply, item("5000", "km", "ran"))

    events = ask("ran 5k today")

    assert card_of(events) is None
    assert said(events) == "How much was it?"


# ---------- Joined amounts, corrections and workout details ----------

def test_a_mix_of_digits_and_size_words_is_one_amount():
    assert values("paid 2 lakh 50 thousand") == {Decimal("250000")}
    assert values("paid 5 hundred") == {Decimal("500")}


def test_a_phrase_with_sizes_in_the_wrong_order_is_not_guessed():
    assert values("two thousand million") == set()


def test_money_for_running_things_is_still_money():
    assert values("spent 5k on running shoes") == {Decimal("5000")}


@pytest.mark.parametrize("message", ["sorry, it was three hundred fifty", "actually fifty", "make that 1.2k"])
def test_a_correction_in_words_is_seen_as_one(message):
    assert parse.is_correction(message)


def test_ordinary_talk_is_not_a_correction():
    assert not parse.is_correction("it was one of those days")


def test_workout_details_written_in_words_are_kept():
    raw = {"sets": 3, "reps": 10}

    assert tracker_workout.grounded(raw, "did three sets of ten") == {"sets": 3, "reps": 10}
