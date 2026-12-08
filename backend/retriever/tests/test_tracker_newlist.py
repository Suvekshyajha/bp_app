""""Create a new list" said in chat makes a Tracker list, by code."""

import pytest

import tracker_lists
import tracker_newlist as newlist
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, tracker  # noqa: F401


def made():
    return [(x["name"], x["kind"], x["checklist"]) for x in tracker_lists.all_lists(USER) if not x["is_default"]]


def say(message):
    return done_of(ask(message)).answer


@pytest.mark.parametrize("message, expected", [
    ("add a new list", (None, None, "spending")),
    ("create a list", (None, None, "spending")),
    ("make a list called workout checklist", ("Workout", True, "spending")),
    ("please create a new list called Groceries", ("Groceries", None, "spending")),
    ("make a list named Trip, not a checklist", ("Trip", False, "spending")),
    ("create a new workout list called Gym", ("Gym", False, "workout")),
    ("make a new shopping list called Diwali", ("Diwali", True, "spending")),
    ("add a checklist called Packing", ("Packing", True, "spending")),
])
def test_requests_that_are_read(message, expected):
    found = newlist.read_request(message)

    assert (found["name"], found["checklist"], found["kind"]) == expected


@pytest.mark.parametrize("message", [
    "make a list of movies", "make me a new list of ideas for dinner", "create a list in python",
    "how do I create a new list?", "add milk to the list", "I made a list yesterday",
])
def test_ordinary_talk_about_lists_is_left_alone(message):
    assert newlist.read_request(message) is None


def test_it_asks_the_name_then_whether_it_is_a_checklist(tracker):  # noqa: F811
    assert say("add a new list") == newlist.NAME_QUESTION
    second = say("groceries")
    assert "checklist" in second and "tick" in second and made() == []

    assert "Groceries" in say("yes")
    assert made() == [("Groceries", "spending", True)]


def test_answering_no_makes_a_normal_list(tracker):  # noqa: F811
    say("create a new list called Travel")
    say("no")

    assert made() == [("Travel", "spending", False)]


def test_a_name_with_checklist_is_created_directly(tracker):  # noqa: F811
    events = ask("make a list called workout checklist")

    assert made() == [("Workout", "spending", True)] and card_of(events) is None


def test_the_workout_kind_is_kept_through_the_name_question(tracker):  # noqa: F811
    say("create a new workout list")
    say("Gym")

    assert made() == [("Gym", "workout", False)]


def test_a_taken_name_creates_nothing(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Travel", "spending")

    assert "already" in say("create a new list called travel")
    assert len(made()) == 1


@pytest.mark.parametrize("answer", ["cancel", "never mind"])
def test_it_can_be_cancelled(tracker, answer):  # noqa: F811
    say("add a new list")

    assert say(answer) == newlist.CANCELLED and made() == []


def test_changing_the_subject_is_ordinary_chat(tracker):  # noqa: F811
    say("add a new list")

    assert say("what is the capital of Nepal?") == "ok" and made() == []
