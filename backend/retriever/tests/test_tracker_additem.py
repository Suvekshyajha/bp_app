"""Adding to a named list from chat, and the wordings that were missed."""

import asyncio

import pytest

import llm
import tracker_repo as tracker_records
from turn import resolve_facts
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


def records_of(name):
    wanted = next(x["id"] for x in tracker_lists.all_lists(USER) if x["name"] == name)

    return [r["category"] for r in tracker_records.list_records(USER, None, None, None, 20, list_id=wanted)["items"]]


def approve(card, **changes):
    return asyncio.run(resolve_facts(USER, card.thread_id, [{"index": i["index"], "approve": True, **changes} for i in card.items]))


def test_priceless_checklist_items_are_really_saved(groceries):
    approve(card_of(ask("add rice to the groceries list")))

    assert records_of("Groceries") == ["rice"]


def test_the_card_can_move_a_record_to_another_list(groceries):
    groceries["items"] = [item(amount="400", unit="rs", category="petrol")]
    other = tracker_lists.create_list(USER, "Travel", "spending")

    approve(card_of(ask("spent 400 rs on petrol")), list_id=other["id"])

    assert records_of("Travel") == ["petrol"]


def test_a_misspelt_list_name_is_understood(groceries):
    assert tracker_lists.find_in_text(USER, "spent 400rs on petrol add in epxense")["name"] == "Expenses"


def test_without_a_name_the_models_pick_is_proposed(groceries):
    groceries["items"] = [{**item(amount="90", unit="rs", category="milk"), "list": "Groceries"}]

    assert card_of(ask("spent 90 rs on milk")).items[0]["list_name"] == "Groceries"


MIXED = "spent 500rs on oil ,400rs on petrol and did 50 benchpress"


def money(reply):
    reply["items"] = [item(amount="500rs", unit="rs", category="oil"), item(amount="400rs", unit="rs", category="petrol")]


def test_spending_and_exercise_in_one_message_go_to_their_lists(groceries):
    money(groceries)
    tracker_lists.create_list(USER, "Gym", "workout")

    card = card_of(ask(MIXED))

    assert [(i["category"], i["list_name"]) for i in card.items] == [
        ("oil", "Expenses"), ("petrol", "Expenses"), ("benchpress", "Gym"),
    ]
    approve(card)
    assert records_of("Gym") == ["benchpress"] and sorted(records_of("Expenses")) == ["oil", "petrol"]


def test_without_a_workout_list_the_exercise_is_mentioned(groceries):
    money(groceries)

    events = ask(MIXED)

    assert len(card_of(events).items) == 2 and "workout list" in done_of(events).answer


def test_several_exercises_alone_go_to_the_workout_list(groceries):
    tracker_lists.create_list(USER, "Gym", "workout")

    card = card_of(ask("did 30 pushups and 20 squats"))

    assert [(i["category"], i["list_name"]) for i in card.items] == [("pushups", "Gym"), ("squats", "Gym")]


def test_a_question_about_one_item_keeps_the_exercise_apart(groceries):
    tracker_lists.create_list(USER, "Gym", "workout")
    groceries["items"] = [item(amount="500rs", unit="rs", category=""), item(amount="400rs", unit="rs", category="petrol")]

    assert done_of(ask(MIXED)).answer == "What was the 500 for?"

    money(groceries)
    card = card_of(ask("oil"))

    assert [(i["category"], i["list_name"]) for i in card.items] == [
        ("oil", "Expenses"), ("petrol", "Expenses"), ("benchpress", "Gym"),
    ]
