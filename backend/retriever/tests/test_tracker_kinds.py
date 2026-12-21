"""Habits and books read from a chat message by code: what counts, and what must stay ordinary chat."""

from datetime import date

import pytest

import tracker_kinds

TODAY = date(2026, 12, 21)
HABITS = {"id": "h1", "name": "Habits", "kind": "habit"}
BOOKS = {"id": "b1", "name": "Books", "kind": "reading"}
SPENDING = {"id": "s1", "name": "Groceries", "kind": "spending"}
LISTS = [SPENDING, HABITS, BOOKS]


def read(message, lists=LISTS):
    return tracker_kinds.read(message, lists, TODAY)


@pytest.mark.parametrize("message, name", [
    ("meditated in Habits", "meditated"),
    ("Meditated in habits", "meditated"),
    ("did yoga in my habits", "yoga"),
    ("add yoga to the habits list", "yoga"),
    ("log meditation in Habits please", "meditation"),
    ("I just did stretching in Habits.", "stretching"),
])
def test_a_habit_is_what_is_left_after_the_list_and_the_filler(message, name):
    found = read(message)

    assert found["list"] is HABITS and found["category"] == name
    assert found["day"] == TODAY and found["assumed"] is True


@pytest.mark.parametrize("message, name", [
    ("finished Dune in Books", "dune"),
    ("I read Emma in my books", "emma"),
    ("completed The Hobbit in Books", "the hobbit"),
    ("just finished reading Ulysses in Books", "ulysses"),
    ("add Persuasion to Books", "persuasion"),
])
def test_a_book_is_the_title_without_the_verb(message, name):
    found = read(message)

    assert found["list"] is BOOKS and found["category"] == name


def test_the_day_words_today_and_yesterday_are_read_and_marked_as_said():
    yesterday = read("meditated yesterday in Habits")
    today = read("meditated today in Habits")

    assert (yesterday["day"], yesterday["assumed"], yesterday["category"]) == (date(2026, 12, 20), False, "meditated")
    assert (today["day"], today["assumed"]) == (TODAY, False)


@pytest.mark.parametrize("message", [
    "I love books",                       # the list name without a preposition
    "what are the best books?",           # a question
    "Habits are hard to build",
    "in Habits",                          # nothing logged
    "done in Habits",                     # only filler
    "spent 50 in Habits",                 # a number: the ordinary record path answers
    "read chapter 3 in Books",
    "meditated in Gym",                   # no such list
    "x" * 300 + " in Habits",             # too long to be a statement
    "",
])
def test_everything_else_stays_ordinary_chat(message):
    assert read(message) is None


def test_a_spending_list_is_never_read_here():
    assert read("milk in Groceries") is None


def test_the_longest_matching_list_name_wins():
    both = [HABITS, {"id": "h2", "name": "Daily habits", "kind": "habit"}]

    assert read("meditated in daily habits", both)["list"]["id"] == "h2"


def test_a_title_over_40_characters_is_not_taken():
    assert read("finished " + "a very long title " * 4 + "in Books") is None


def test_the_text_is_kept_as_plain_words():
    found = read('finished "Dune" <b>x</b> in Books')

    assert found["category"] == '"dune" <b>x</b>'
