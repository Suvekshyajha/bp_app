"""Ticking by typing, "I bought X", and the price asked for when an item has none yet."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

import chat_actions
import tracker_budget
import tracker_lists
import tracker_rates
import tracker_repo
import tracker_tick
import turn
from test_fact_approval import USER, ask, proposed  # noqa: F401
from test_tracker_turn import done_of, tracker  # noqa: F401

DAY = date(2026, 12, 5)
OTHER = "u2"
PRICE = tracker_tick.PRICE_QUESTION


@pytest.fixture(autouse=True)
def database(session_factory):
    return session_factory


def checklist(budget="5000", unit="", name="Groceries", user=USER):
    made = tracker_lists.create_list(user, name, "spending", checklist=True)

    if budget:
        tracker_lists.write_budget(user, made["id"], budget, unit)

    return made


def add(list_id, category, amount="60", unit="", user=USER):
    record_id = str(uuid.uuid4())
    assert tracker_repo.save_record(user, record_id, Decimal(amount), unit, category, DAY, "m", "c", list_id=list_id)

    return record_id


def said(message, history=None, user=USER):
    return chat_actions.tick_reply(user, message, history or [])


def asked(first, question):
    return [{"role": "user", "content": first}, {"role": "assistant", "content": question}]


def record(record_id):
    return next(r for r in tracker_repo.list_records(USER, None, None, None, 100)["items"] if r["id"] == record_id)


# ---------- Typed ticks ----------

def test_ticking_an_item_says_where_the_budget_stands_and_asks_for_the_card():
    made = checklist()
    milk = add(made["id"], "milk", "60")
    add(made["id"], "eggs", "40")

    found = said("tick milk")

    assert found == {"text": "Ticked off: milk. Groceries: 4,940 left of 5,000.", "list_ids": [made["id"]]}
    assert record(milk)["done"] is True


def test_unticking_gives_the_money_back():
    made = checklist()
    milk = add(made["id"], "milk", "60")
    said("tick milk")

    assert said("untick milk") == {
        "text": "Unticked: milk. Groceries: 5,000 left of 5,000.", "list_ids": [made["id"]],
    }
    assert record(milk)["done"] is False


def test_ticking_twice_takes_the_money_off_once():
    made = checklist()
    add(made["id"], "milk", "60")
    said("tick milk")

    assert said("tick milk")["text"] == "Ticked off: milk. Groceries: 4,940 left of 5,000."


def test_a_list_without_a_budget_ticks_as_before_with_no_card():
    made = checklist(budget=None)
    add(made["id"], "milk", "60")

    assert said("tick milk") == {"text": "Ticked off: milk.", "list_ids": []}


def test_an_item_with_no_price_on_a_list_with_a_budget_asks_what_it_cost_and_is_not_ticked():
    made = checklist()
    bread = add(made["id"], "bread", "0")

    assert said("tick bread") == {"text": PRICE.format(name="bread"), "list_ids": []}
    assert record(bread)["done"] is False


def test_an_item_with_no_price_on_a_list_with_no_budget_is_ticked_without_asking():
    made = checklist(budget=None)
    bread = add(made["id"], "bread", "0")

    assert said("tick bread")["text"] == "Ticked off: bread."
    assert record(bread)["done"] is True


def test_priced_items_are_ticked_and_the_unpriced_one_is_asked_about():
    made = checklist()
    eggs, bread = add(made["id"], "eggs", "40"), add(made["id"], "bread", "0")

    found = said("tick eggs and bread")

    assert found["text"] == "Ticked off: eggs. Groceries: 4,960 left of 5,000. How much was the bread?"
    assert (record(eggs)["done"], record(bread)["done"]) == (True, False)


def test_a_tick_said_along_with_something_to_save_is_left_to_the_other_reader():
    made = checklist()
    add(made["id"], "eggs", "40")

    assert said("tick eggs and add milk 30") is None


def test_only_the_users_own_items_are_ticked():
    theirs = checklist(user=OTHER)
    milk = add(theirs["id"], "milk", "60", user=OTHER)

    assert said("tick milk")["text"] == "Only items on a checklist can be ticked off."
    assert said("I bought milk") is None
    assert next(r for r in tracker_repo.list_records(OTHER, None, None, None, 10)["items"] if r["id"] == milk)["done"] is False


# ---------- "I bought ..." ----------

@pytest.mark.parametrize("message", [
    "I bought milk", "i bought the milk", "bought milk", "just bought some milk", "I got milk", "I bought milk.",
])
def test_the_ways_of_saying_you_bought_it(message):
    made = checklist()
    milk = add(made["id"], "milk", "60")

    assert said(message)["text"] == "Ticked off: milk. Groceries: 4,940 left of 5,000."
    assert record(milk)["done"] is True


def test_buying_several_things_ticks_them_all():
    made = checklist()
    add(made["id"], "milk", "60")
    add(made["id"], "eggs", "40")

    assert said("I bought milk and eggs")["text"] == "Ticked off: milk, eggs. Groceries: 4,900 left of 5,000."


def test_a_plural_matches_the_item():
    made = checklist()
    add(made["id"], "egg", "40")

    assert said("I bought eggs")["text"].startswith("Ticked off: egg.")


def test_the_price_said_is_what_it_cost():
    made = checklist()
    milk = add(made["id"], "milk", "60")

    found = said("I bought milk for 70")

    assert found["text"] == "Ticked off: milk. Groceries: 4,930 left of 5,000."
    assert record(milk)["amount"] == Decimal("70")


def test_an_item_with_no_price_gets_the_price_from_the_message():
    made = checklist()
    bread = add(made["id"], "bread", "0")

    assert said("I bought bread for 45 rs")["text"] == "Ticked off: bread. Groceries: 4,955 left of 5,000."
    assert (record(bread)["amount"], record(bread)["unit"], record(bread)["done"]) == (Decimal("45"), "rs", True)


def test_without_a_price_an_unpriced_item_asks_and_the_answer_finishes_it():
    made = checklist()
    bread = add(made["id"], "bread", "0")

    assert said("I bought bread") == {"text": PRICE.format(name="bread"), "list_ids": []}

    answered = said("45", asked("I bought bread", PRICE.format(name="bread")))

    assert answered == {"text": "Ticked off: bread. Groceries: 4,955 left of 5,000.", "list_ids": [made["id"]]}
    assert (record(bread)["amount"], record(bread)["done"]) == (Decimal("45"), True)


@pytest.mark.parametrize("answer, amount", [("45 Rs", "45"), ("it's 45", "45"), ("1,200", "1200")])
def test_the_ways_of_answering_how_much(answer, amount):
    made = checklist(budget="5000")
    bread = add(made["id"], "bread", "0")

    said(answer, asked("I bought bread", PRICE.format(name="bread")))

    assert record(bread)["amount"] == Decimal(amount) and record(bread)["done"] is True


@pytest.mark.parametrize("answer", ["0", "-5", "it's -5"])
def test_a_bad_price_is_refused_and_nothing_is_ticked(answer):
    made = checklist()
    bread = add(made["id"], "bread", "0")

    found = said(answer, asked("I bought bread", PRICE.format(name="bread")))

    assert found == {"text": tracker_tick.BAD_PRICE, "list_ids": []} and record(bread)["done"] is False


@pytest.mark.parametrize("message", ["I bought milk for 0", "bought milk for -5"])
def test_a_bad_price_in_the_message_is_refused_too(message):
    made = checklist()
    milk = add(made["id"], "milk", "60")

    assert said(message) == {"text": tracker_tick.BAD_PRICE, "list_ids": []}
    assert (record(milk)["done"], record(milk)["amount"]) == (False, Decimal("60"))


def test_an_answer_that_is_not_a_price_is_left_to_ordinary_chat():
    made = checklist()
    add(made["id"], "bread", "0")

    assert said("never mind", asked("I bought bread", PRICE.format(name="bread"))) is None
    assert said("what is the weather", asked("I bought bread", PRICE.format(name="bread"))) is None


@pytest.mark.parametrize("message", [
    "I bought milk for 60",            # nothing called milk on a checklist: an ordinary expense
    "I bought milk and sugar",         # sugar is not on the list
    "I bought milk and eggs for 100",  # one price for two things
    "I bought a car",
    "I got paid 5000",
])
def test_buying_something_that_is_not_on_a_checklist_is_left_alone(message):
    made = checklist()
    add(made["id"], "eggs", "40")
    milk_list = checklist(budget=None, name="Other")
    add(milk_list["id"], "tea", "10")

    assert said(message) is None


def test_an_item_already_ticked_is_not_bought_again():
    made = checklist()
    milk = add(made["id"], "milk", "60")
    tracker_repo.set_done(USER, milk, True)

    assert said("I bought milk for 60") is None


def test_with_two_items_of_the_same_name_the_oldest_is_ticked():
    made = checklist()
    first, second = add(made["id"], "milk", "60"), add(made["id"], "milk", "70")

    said("I bought milk")

    assert (record(first)["done"], record(second)["done"]) == (True, False)


def test_a_converted_item_says_so():
    made = checklist(unit="INR")
    add(made["id"], "milk", "160", unit="Rs")
    tracker_rates.set_rate(USER, Decimal("1"), "INR", Decimal("1.6"), "Rs")

    assert said("I bought milk")["text"] == "Ticked off: milk. Groceries: 4,900 INR left of 5,000 INR. Converted from Rs."


def test_concerns_ticking_is_true_for_ticks_buys_and_the_price_question():
    assert chat_actions.concerns_ticking("tick milk", [])
    assert chat_actions.concerns_ticking("I bought milk", [])
    assert chat_actions.concerns_ticking("45", asked("I bought bread", PRICE.format(name="bread")))
    assert not chat_actions.concerns_ticking("hello", [])
    assert not chat_actions.concerns_ticking("my groceries budget is 5000", [])


# ---------- Through the real turn ----------

def say(message):
    return done_of(ask(message)).answer


def test_in_a_chat_a_tick_shows_the_budget_card(tracker):  # noqa: F811
    made = checklist()
    add(made["id"], "milk", "60")

    events = ask("tick milk")

    assert done_of(events).answer == "Ticked off: milk. Groceries: 4,940 left of 5,000."
    shown = [e for e in events if isinstance(e, turn.BudgetShown)]
    assert [e.card["list_id"] for e in shown] == [made["id"]]
    assert shown[0].card["spent"] == "60" and [i["done"] for i in shown[0].card["items"]] == [True]


def test_in_a_chat_the_price_question_and_its_answer_join_up(tracker):  # noqa: F811
    made = checklist()
    bread = add(made["id"], "bread", "0")

    assert say("I bought bread") == PRICE.format(name="bread")
    assert say("45") == "Ticked off: bread. Groceries: 4,955 left of 5,000."
    assert (record(bread)["amount"], record(bread)["done"]) == (Decimal("45"), True)


def test_in_a_chat_buying_something_not_on_a_list_is_still_an_expense(tracker):  # noqa: F811
    made = checklist()
    add(made["id"], "eggs", "40")

    events = ask("I bought milk for 60")

    assert not [e for e in events if isinstance(e, turn.BudgetShown)]
    assert tracker_budget.status(USER, made["id"])["spent"] == "0"
