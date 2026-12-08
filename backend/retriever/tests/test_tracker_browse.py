"""Asking which lists there are, and what is in one: read by code, added in code."""

from datetime import date
from decimal import Decimal
import uuid

import pytest

import tracker_lists
import tracker_repo
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, tracker  # noqa: F401


@pytest.fixture
def lists(tracker):  # noqa: F811
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")

    for amount, category in (("500", "oil"), ("1400", "rice")):
        tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal(amount), "rs", category, date(2026, 12, 1), "m", "c", list_id=groceries["id"])


def say(message):
    return done_of(ask(message)).answer


@pytest.mark.parametrize("message", [
    "how many list i have on tracker", "how many lists do I have?", "show my tracker lists", "what lists do i have",
])
def test_the_lists_are_named(lists, message):
    reply = say(message)

    assert "2 lists" in reply and "1. Expenses" in reply and "2. Groceries" in reply


@pytest.mark.parametrize("choice", ["groceries", "2", "show groceries list", "the Groceries one"])
def test_choosing_one_shows_its_items_and_total(lists, choice):
    say("how many lists do i have")

    reply = say(choice)

    assert "oil: 500 rs" in reply and "rice: 1400 rs" in reply and "Total: 1900 rs" in reply


def test_a_list_can_be_asked_for_directly(lists):
    assert "Total: 1900 rs" in say("show me the groceries list")


def test_an_empty_list_is_said(lists):
    assert "empty" in say("show my expenses list")


@pytest.mark.parametrize("message", ["how many lists are in python?", "show me a list of movies"])
def test_other_talk_is_ordinary_chat(lists, message):
    assert say(message) == "ok"


@pytest.mark.parametrize("message", [
    "can you show all my groceries list", "show me all of my grocery list", "what is in my groceries list",
    "show all items in my groceries list", "can yo show my groceries",
    "what's on the grocery list?",
])
def test_other_ways_of_asking_for_one_list(lists, message):
    assert "Total: 1900 rs" in say(message)


@pytest.mark.parametrize("message", [
    "list names in my tracker", "what are my list names", "tell me the names of my lists", "my tracker lists",
    "can u show all the lists in tracker", "which lists have i made",
])
def test_many_ways_of_asking_for_the_lists(lists, message):
    assert "2 lists" in say(message)


@pytest.mark.parametrize("message", [
    "whats in my groceries list", "what's inside groceries list", "display groceries list", "groceries list items",
    "tell me what is on my grocery list", "check my groceries",
])
def test_many_ways_of_asking_for_a_list(lists, message):
    assert "Total: 1900 rs" in say(message)


@pytest.mark.parametrize("message", [
    "what should i buy for my groceries list", "whats in my groceries bag", "how do lists work in python",
    "give me ideas for a grocery list", "show me a list of movies",
])
def test_talk_that_only_mentions_a_list_is_left_alone(lists, message):
    assert say(message) == "ok"


@pytest.mark.parametrize("message", [
    "show all items in groceries and total", "show groceries with the total", "show items in groceries",
    "show my groceries and totals please", "groceries items and total",
])
def test_a_list_name_with_total_or_items_but_no_word_list(lists, message):
    assert "Total: 1900 rs" in say(message)


@pytest.mark.parametrize("message", [
    "whats in Groceries", "what is in groceries", "what's inside groceries", "show groceries", "open groceries",
    "check groceries", "show me groceries",
])
def test_a_list_name_alone_is_enough(lists, message):
    assert "Total: 1900 rs" in say(message)


@pytest.mark.parametrize("message", ["what is in a samosa", "show me the weather", "what is groceries", "i am in groceries"])
def test_similar_talk_is_still_chat(lists, message):
    assert say(message) == "ok"
