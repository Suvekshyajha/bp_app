"""Adding to a named list from chat, and the wordings that were missed."""

import pytest

import llm
import tracker_lists
import tracker_newlist as newlist
import tracker_parse as parse
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, item, stored, tracker  # noqa: F401


@pytest.fixture
def groceries(tracker, monkeypatch):  # noqa: F811
    reply = {"items": []}

    async def extract(message, categories, last, **extra):
        return [dict(entry) for entry in reply["items"]]

    monkeypatch.setattr(llm, "extract_records", extract)
    tracker_lists.create_list(USER, "Groceries", "spending", True)

    return reply


@pytest.mark.parametrize("message", [
    "i want to add a item on the groceries list", "add an item to my groceries list", "add items in groceries lsit",
])
def test_asking_to_add_to_a_list_asks_what(groceries, message):
    assert done_of(ask(message)).answer == parse.item_question("Groceries")


def test_the_next_message_goes_into_that_list(groceries):
    ask("i want to add a item on the groceries list")
    groceries["items"] = [item(amount="1400", unit="", category="rice")]

    card = card_of(ask("i spent 1400 rs on rice"))

    assert [(i["category"], i["list_name"], i["unit"]) for i in card.items] == [("rice", "Groceries", "rs")]


def test_items_without_a_price_go_straight_on_a_checklist(groceries):
    ask("add an item to the groceries list")

    card = card_of(ask("milk and eggs"))

    assert [(i["category"], i["list_name"]) for i in card.items] == [("milk", "Groceries"), ("eggs", "Groceries")]


def test_the_item_can_be_in_the_same_message(groceries):
    card = card_of(ask("add rice to the groceries list"))

    assert [(i["category"], i["list_name"]) for i in card.items] == [("rice", "Groceries")]


def test_a_list_that_does_not_exist_is_said(groceries):
    assert "no list called" in done_of(ask("add an item to the party list")).answer


def test_adding_to_some_other_list_is_ordinary_chat(groceries):
    assert done_of(ask("add a joke to the list")).answer == "ok"


@pytest.mark.parametrize("message, name", [
    ("i want to make a new list shopping list make it a tick off lsit", "Shopping"),
    ("make a new list Diwali list as a tick off list", "Diwali"),
    ("create a new list called Trip and make it a to-do list", "Trip"),
])
def test_other_wordings_for_a_tick_off_list(message, name):
    found = newlist.read_request(message)

    assert (found["name"], found["checklist"]) == (name, True)
