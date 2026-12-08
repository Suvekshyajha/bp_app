"""After "I went to the gym" the answer ends with an offer to log the workout."""

import pytest

import llm
import tracker_lists
import tracker_parse as parse
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, item, stored, tracker  # noqa: F401


@pytest.fixture
def gym(tracker, monkeypatch):  # noqa: F811
    calls, reply = [], {"items": []}

    async def extract(message, categories, last, **extra):
        calls.append({"message": message, **extra})
        return reply["items"]

    monkeypatch.setattr(llm, "extract_records", extract)
    tracker_lists.create_list(USER, "Fitness", "workout")

    return calls, reply


@pytest.mark.parametrize("message", [
    "I went to the gym", "went to gym today", "I just got back from the gym.", "I hit the gym this morning",
    "I worked out", "i did a workout yesterday",
])
def test_a_plain_workout_statement_is_seen(message):
    assert parse.is_workout_visit(message)


@pytest.mark.parametrize("message", [
    "should I go to the gym?", "I did not go to the gym", "I went to the gym and my ex was there",
    "the gym is closed", "I worked out the answer", "I went to the gym for 30 minutes",
])
def test_other_talk_about_a_gym_is_not(message):
    assert not parse.is_workout_visit(message)


def test_the_offer_follows_the_normal_answer_without_a_model_call(gym):
    calls, _ = gym

    events = ask("I went to the gym")

    assert done_of(events).answer == "ok\n\n" + parse.workout_offer("Fitness")
    assert calls == [] and card_of(events) is None and stored() == []


def test_a_user_with_no_workout_list_gets_no_offer(tracker):  # noqa: F811
    assert done_of(ask("I went to the gym")).answer == "ok"


def test_the_reply_to_the_offer_gives_a_card_for_that_list(gym):
    calls, reply = gym
    ask("I went to the gym")
    reply["items"] = [{**item(category="bench press"), "sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg"}]

    card = card_of(ask("bench press 3x10 at 40 kg felt good"))

    assert [(i["category"], i["list_name"]) for i in card.items] == [("bench press", "Fitness")]
    assert len(calls) == 1 and calls[0]["workout"] is True and stored() == []


@pytest.mark.parametrize("answer", ["no", "not now", "no thanks"])
def test_declining_the_offer_is_ordinary_chat(gym, answer):
    calls, _ = gym
    ask("I went to the gym")

    assert done_of(ask(answer)).answer == "ok" and calls == []


def test_changing_the_subject_after_the_offer_is_ordinary_chat(gym):
    _, reply = gym
    ask("I went to the gym")
    reply["items"] = [item()]

    events = ask("it was really crowded")

    assert done_of(events).answer == "ok" and card_of(events) is None
