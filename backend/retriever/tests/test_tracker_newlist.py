""""Create a new list" said in chat makes a Tracker list, by code."""

from datetime import date
from decimal import Decimal

import pytest

import chat_title
import tracker_lists
import tracker_repo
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


@pytest.mark.parametrize("message, expected", [
    # the settings after the name
    ("make a new list called Groceries: Spending list, checklist ON, no budget, no items", ("Groceries", True, "spending")),
    ("make a new list called Groceries: spending list, checklist on", ("Groceries", True, "spending")),
    ("create a list called Groceries: checklist", ("Groceries", True, "spending")),
    ("create a list called Groceries - checklist, no items", ("Groceries", True, "spending")),
    ("create a list called Trips: spending list, checklist OFF", ("Trips", False, "spending")),
    ("create a list called Trips: no checklist", ("Trips", False, "spending")),
    ("create a list called Trips: spending list", ("Trips", None, "spending")),
    ("create a list called Gym: workout list, no items", ("Gym", False, "workout")),
    ("create a list called Lunch:spending list,checklist on", ("Lunch", True, "spending")),
    # settings that are not all understood leave the whole text as the name
    ("create a list called Trip: Paris", ("Trip: Paris", None, "spending")),
    ("create a list called Food: spending list, with a budget of 5", ("Food: spending list, with a budget of 5", None, "spending")),
    ("create a list called Mid-term plans", ("Mid-term plans", None, "spending")),
    # said both ways, or a workout checklist: nothing is guessed
    ("create a list called Odd: checklist on, checklist off", ("Odd: checklist on, checklist off", None, "spending")),
    ("create a list called Odd: workout list, checklist on", ("Odd: workout list, checklist on", None, "spending")),
])
def test_settings_said_after_the_name_are_read(message, expected):
    found = newlist.read_request(message)

    assert (found["name"], found["checklist"], found["kind"]) == expected


def test_the_sentence_makes_the_checklist_without_asking(tracker):  # noqa: F811
    reply = say("make a new list called Groceries: Spending list, checklist ON, no budget, no items")

    assert reply == 'Done. I created the checklist "Groceries". You can find it on the Tracker page.'
    assert made() == [("Groceries", "spending", True)]
    assert tracker_lists.all_lists(USER)[-1]["budget"] == ""


def test_a_list_request_that_says_budget_never_sets_one(tracker):  # noqa: F811
    say("make a new list called Groceries: spending list, checklist on, with a budget of 5000")

    assert [x for x in tracker_lists.all_lists(USER) if x["budget"]] == []


def test_settings_with_no_checklist_answer_ask_about_it(tracker):  # noqa: F811
    assert "checklist" in say("create a list called Trips: spending list, no items")
    assert made() == []

    say("no")

    assert made() == [("Trips", "spending", False)]


def test_a_workout_list_with_settings_is_made_directly(tracker):  # noqa: F811
    say("create a list called Gym: workout list, no items")

    assert made() == [("Gym", "workout", False)]


def test_a_name_that_is_too_long_is_still_refused(tracker):  # noqa: F811
    reply = say("create a list called " + "x" * 41 + ": spending list, checklist on")

    assert reply == f"A list name can be at most {tracker_lists.MAX_NAME_CHARS} characters." and made() == []


def test_a_name_already_used_is_refused_with_settings_too(tracker):  # noqa: F811
    say("create a list called Groceries: checklist on")

    assert say("create a list called groceries: spending list, checklist on") == 'You already have a list called "Groceries".'
    assert len(made()) == 1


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


# ---------- "another list for Lunch for spending" and "no name it lunch" ----------

@pytest.mark.parametrize("message, expected", [
    ("create another list for Lunch for spending", ("Lunch", None, "spending")),
    ("make one more list for Trips as a spending list", ("Trips", None, "spending")),
    ("create a list called Lunch for spending", ("Lunch", None, "spending")),
    ("create another list called Lunch for expenses", ("Lunch", None, "spending")),
    ("create another list called Trips", ("Trips", None, "spending")),
    ("create a list called Gym for workouts", ("Gym", False, "workout")),
    ("create another list for Gym as a workout list", ("Gym", False, "workout")),
    ("create another list", (None, None, "spending")),
])
def test_another_list_and_a_kind_said_after_the_name_are_read(message, expected):
    found = newlist.read_request(message)

    assert (found["name"], found["checklist"], found["kind"]) == expected


@pytest.mark.parametrize("message", ["make a list for dinner ideas", "create another list of movies I want to see"])
def test_a_list_for_a_purpose_is_still_ordinary_talk(message):
    assert newlist.read_request(message) is None


def test_the_kind_is_not_part_of_the_name(tracker):  # noqa: F811
    assert 'Should "Lunch" be a checklist?' in say("create another list for Lunch for spending")

    say("no")

    assert made() == [("Lunch", "spending", False)]


@pytest.mark.parametrize("answer, checklist", [
    ("no name it lunch", False), ("No, call it Lunch", False), ("yes call it Lunch", True),
    ("yes, it's called Lunch", True), ("nope named lunch", False),
])
def test_the_answer_can_give_the_name_too(tracker, answer, checklist):  # noqa: F811
    say("create another list for Lunch for spending")

    assert "Lunch" in say(answer) and made() == [("Lunch", "spending", checklist)]


def test_the_answer_can_give_a_different_name(tracker):  # noqa: F811
    say("create another list for Lunch for spending")

    say("yes name it Meals")

    assert made() == [("Meals", "spending", True)]


def test_a_name_in_the_answer_is_not_taken_for_ticking_an_item(tracker):  # noqa: F811
    groceries = tracker_lists.create_list(USER, "Groceries", "spending", True)
    tracker_lists.write_budget(USER, groceries["id"], "5000", "")
    assert tracker_repo.save_record(USER, "lunch-item", Decimal(0), "", "lunch", date(2026, 12, 10), "m", "c", list_id=groceries["id"])
    say("create another list for Lunch for spending")

    reply = say("no name it lunch")

    assert "How much was" not in reply and ("Lunch", "spending", False) in made()


def test_a_name_already_used_in_the_answer_is_refused(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Lunch", "spending", False)
    say("create another list for Meals for spending")

    assert say("no name it lunch") == 'You already have a list called "Lunch".'
    assert made() == [("Lunch", "spending", False)]


def test_a_chat_that_starts_with_a_typed_command_is_given_a_short_title_too(tracker, monkeypatch):  # noqa: F811
    named = []

    async def update(user_id, conversation_id):
        named.append((user_id, conversation_id))

    monkeypatch.setattr(chat_title, "update", update)

    say("create a list called Groceries")

    assert named == [(USER, CHAT)]


@pytest.mark.parametrize("message, expected", [
    ("create a list called Gym", ("Gym", "workout", False)),
    ("make a new list called gym", ("Gym", "workout", False)),
    ("create a list called Workouts", ("Workouts", "workout", False)),
    ("make a list named Yoga", ("Yoga", "workout", False)),
    ("create a spending list called Gym", ("Gym", "spending", None)),
    ("make a list called Gym for spending", ("Gym", "spending", None)),
    ("make a list called Gym: spending list, checklist ON", ("Gym", "spending", True)),
    ("create a list called Groceries", ("Groceries", "spending", None)),
    ("create a list called Gym equipment", ("Gym equipment", "spending", None)),
    ("create a list called Gym log", ("Gym log", "workout", False)),
])
def test_a_list_named_like_a_workout_is_a_workout_list_unless_spending_is_said(message, expected):
    found = newlist.read_request(message)

    assert (found["name"], found["kind"], found["checklist"]) == expected


def test_a_gym_list_asked_for_in_chat_is_made_as_a_workout_list(tracker):  # noqa: F811
    say("create a list called Gym")

    assert made() == [("Gym", "workout", False)]


def test_a_name_given_after_the_question_is_a_workout_list_when_it_is_a_gym(tracker):  # noqa: F811
    say("create a list")
    say("Gym")

    assert made() == [("Gym", "workout", False)]
