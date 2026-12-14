"""Renaming a Tracker list from chat, by code."""

import pytest

import tracker_lists
import tracker_rename as rename
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, tracker  # noqa: F401


def names():
    return sorted(x["name"] for x in tracker_lists.all_lists(USER) if not x["is_default"])


def say(message):
    return done_of(ask(message)).answer


@pytest.mark.parametrize("message, expected", [
    ("rename my groceries list to Shopping", ("groceries list", "Shopping")),
    ("Rename groceries to Shopping", ("groceries", "Shopping")),
    ("please rename the groceries list as \"Weekly shop\"", ("groceries list", "Weekly shop")),
    ("can you rename my groceries list to be called Shopping.", ("groceries list", "Shopping")),
    ("change the name of my groceries list to Shopping", ("groceries list", "Shopping")),
    ("call my groceries list Shopping", ("groceries list", "Shopping")),
])
def test_requests_that_are_read(message, expected):
    assert rename.read(message) == expected


@pytest.mark.parametrize("message", [
    "rename my journal to Diary 2", "rename my diary to Notes", "how do I rename a list?",
    "call my mother", "hello", "I will rename the file tomorrow",
])
def test_other_talk_is_left_alone(message):
    assert rename.read(message) is None


def test_a_list_is_renamed_at_once_and_its_items_stay(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Groceries", "spending", True)

    reply = say("rename my groceries list to Shopping")

    assert reply == 'Done. "Groceries" is now called "Shopping".'
    assert names() == ["Shopping"]


def test_the_old_name_can_be_the_singular_or_any_case(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Groceries", "spending", True)

    say("RENAME MY GROCERY LIST TO Food")

    assert names() == ["Food"]


def test_only_a_capital_change_is_a_rename(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "groceries", "spending", False)

    assert say("rename groceries to Groceries") == 'Done. "groceries" is now called "Groceries".'
    assert names() == ["Groceries"]


def test_the_same_name_changes_nothing(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Groceries", "spending", False)

    assert say("rename groceries to Groceries") == rename.SAME
    assert say("rename my groceries list to Groceries") == rename.SAME
    assert names() == ["Groceries"]


def test_a_list_that_is_not_there_is_not_made_up(tracker):  # noqa: F811
    assert say("rename my holidays list to Trips") == rename.NO_LIST
    assert names() == []


def test_a_name_already_used_is_refused_and_nothing_changes(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Groceries", "spending", False)
    tracker_lists.create_list(USER, "Trips", "spending", False)

    assert say("rename groceries to trips") == 'You already have a list called "trips".'
    assert names() == ["Groceries", "Trips"]


def test_a_name_that_is_too_long_is_refused(tracker):  # noqa: F811
    tracker_lists.create_list(USER, "Groceries", "spending", False)

    reply = say("rename groceries to " + "x" * 41)

    assert reply == f"A list name can be at most {tracker_lists.MAX_NAME_CHARS} characters."
    assert names() == ["Groceries"]


def test_the_budget_and_records_stay_with_the_renamed_list(tracker):  # noqa: F811
    made = tracker_lists.create_list(USER, "Groceries", "spending", True)
    tracker_lists.write_budget(USER, made["id"], "5000", "")

    say("rename groceries to Shopping")

    kept = [x for x in tracker_lists.all_lists(USER) if x["id"] == made["id"]]

    assert [x["name"] for x in kept] == ["Shopping"] and kept[0]["budget"]


def test_a_journal_is_not_renamed_here(tracker):  # noqa: F811
    assert "Journal page" in say("rename my journal to Notes")


def test_another_users_list_is_not_found(tracker):  # noqa: F811
    tracker_lists.create_list("someone-else", "Secret", "spending", False)

    assert say("rename secret to Mine") == rename.NO_LIST
    assert [x["name"] for x in tracker_lists.all_lists("someone-else") if not x["is_default"]] == ["Secret"]
