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

    assert said("tick milk") == {"text": "milk is already ticked.", "list_ids": []}
    assert tracker_budget.status(USER, made["id"])["spent"] == "60"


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


@pytest.mark.parametrize("answer", ["-5", "it's -5"])
def test_a_bad_price_is_refused_and_nothing_is_ticked(answer):
    made = checklist()
    bread = add(made["id"], "bread", "0")

    found = said(answer, asked("I bought bread", PRICE.format(name="bread")))

    assert found == {"text": tracker_tick.BAD_PRICE, "list_ids": []} and record(bread)["done"] is False


@pytest.mark.parametrize("message", ["bought milk for -5"])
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


# ---------- Zero is a price; the item named by its words; one of several; already ticked ----------

def test_a_price_of_zero_is_accepted_when_the_item_is_asked_about():
    made = checklist(budget="5000")
    gift = add(made["id"], "gift", "0")

    said("0", asked("I bought a gift", PRICE.format(name="gift")))

    assert record(gift)["amount"] == Decimal("0") and record(gift)["done"] is True


def test_a_price_of_zero_in_the_message_is_accepted():
    made = checklist(budget="5000")
    milk = add(made["id"], "milk", "60")

    said("I bought milk for 0")

    assert record(milk)["amount"] == Decimal("0") and record(milk)["done"] is True


def test_with_two_items_of_one_name_a_tick_takes_the_oldest_and_says_so():
    made = checklist(budget=None)
    first, second = add(made["id"], "milk", "60"), add(made["id"], "milk", "70")

    found = said("tick milk")

    assert record(first)["done"] is True and record(second)["done"] is False
    assert "There are 2" in found["text"] and 'Say "tick all milk"' in found["text"]


def test_tick_all_ticks_every_item_of_that_name():
    made = checklist(budget=None)
    first, second = add(made["id"], "milk", "60"), add(made["id"], "milk", "70")

    said("tick all milk")

    assert record(first)["done"] is True and record(second)["done"] is True


def test_untick_takes_the_newest_ticked_one():
    made = checklist(budget=None)
    first, second = add(made["id"], "milk", "60"), add(made["id"], "milk", "70")
    tracker_repo.set_done(USER, first, True)
    tracker_repo.set_done(USER, second, True)

    said("untick milk")

    assert (record(first)["done"], record(second)["done"]) == (True, False)


def test_ticking_what_is_already_ticked_says_so_and_shows_no_card():
    made = checklist()
    milk = add(made["id"], "milk", "60")
    tracker_repo.set_done(USER, milk, True)

    assert said("tick milk") == {"text": "milk is already ticked.", "list_ids": []}


def test_unticking_what_is_not_ticked_says_so():
    made = checklist()
    add(made["id"], "milk", "60")

    assert said("untick milk") == {"text": "milk is not ticked.", "list_ids": []}


def test_the_capital_letters_of_an_item_do_not_matter():
    made = checklist(budget=None)
    eggs, milk = add(made["id"], "Eggs", "40"), add(made["id"], "Milk", "60")
    tracker_repo.set_done(USER, milk, True)

    said("Untick MILK")
    said("Tick Eggs")

    assert (record(milk)["done"], record(eggs)["done"]) == (False, True)


@pytest.mark.parametrize("message", ["Please tick apples for me", "could you tick the apple off for me please", "tick apples now"])
def test_polite_words_around_an_item_are_not_part_of_its_name(message):
    made = checklist(budget=None)
    apples = add(made["id"], "apples", "30")

    said(message)

    assert record(apples)["done"] is True


def test_set_the_price_of_an_item():
    made = checklist(budget="5000")
    milk = add(made["id"], "milk", "60")

    found = said("set the price of milk to 80")

    assert record(milk)["amount"] == Decimal("80") and found["text"].startswith("The price of milk is now 80.")
    assert found["list_ids"] == [made["id"]]


def test_the_price_can_be_set_to_zero():
    made = checklist(budget=None)
    milk = add(made["id"], "milk", "60")

    assert said("set the price of milk to 0")["text"].startswith("The price of milk is now 0.")
    assert record(milk)["amount"] == Decimal("0")


@pytest.mark.parametrize("message, text", [
    ("set the price of milk to -5", tracker_tick.BAD_PRICE),
    ("set the price of milk to abc", tracker_tick.NOT_A_PRICE),
])
def test_a_bad_price_for_an_item_is_refused_with_a_reason(message, text):
    made = checklist(budget=None)
    milk = add(made["id"], "milk", "60")

    assert said(message) == {"text": text, "list_ids": []} and record(milk)["amount"] == Decimal("60")


def test_a_price_for_an_item_that_does_not_exist_says_so():
    made = checklist(budget=None)
    add(made["id"], "milk", "60")

    assert said("set the price of ham to 500") == {"text": 'I found no item called "ham" on a checklist.', "list_ids": []}


def test_a_typo_in_the_message_is_still_read():
    made = checklist(budget=None)
    jam = add(made["id"], "jam", "60")

    said("Set the price of jam too 500")

    assert record(jam)["amount"] == Decimal("500")


def test_with_two_items_of_one_name_the_price_asks_which_and_the_price_picks_one():
    made = checklist(budget=None)
    first, second = add(made["id"], "milk", "60"), add(made["id"], "milk", "70")

    asking = said("set the price of milk to 80")

    assert "There are 2" in asking["text"] and "priced" in asking["text"]
    assert (record(first)["amount"], record(second)["amount"]) == (Decimal("60"), Decimal("70"))

    said("set the price of milk priced 70 to 80")

    assert (record(first)["amount"], record(second)["amount"]) == (Decimal("60"), Decimal("80"))


def test_a_statement_about_a_price_is_left_to_ordinary_chat():
    made = checklist(budget=None)
    add(made["id"], "milk", "60")

    assert said("the price of bitcoin is 5000") is None


def test_set_the_price_of_something_that_is_not_an_item_says_so():
    made = checklist(budget=None)
    add(made["id"], "milk", "60")

    assert said("set the price of my house to 5000000")["text"] == 'I found no item called "my house" on a checklist.'


def test_with_no_checklist_a_set_price_is_ordinary_chat():
    assert said("set the price of milk to 60") is None


def test_concerns_ticking_is_true_for_set_the_price():
    assert chat_actions.concerns_ticking("set the price of milk to 60", [])


# ---------- With documents chosen ----------

def test_with_documents_chosen_a_tick_that_names_an_item_still_ticks_it():
    made = checklist(budget="5000")
    jam = add(made["id"], "jam", "35")

    found = chat_actions.documents_tick_reply(USER, "Tick jam", [])

    assert record(jam)["done"] is True and found["text"].startswith("Ticked off: jam.") and found["list_ids"] == [made["id"]]


@pytest.mark.parametrize("message", ["tick the box on page 3", "mark this section as done", "what does the document say", "tick"])
def test_with_documents_chosen_other_messages_are_left_to_the_documents(message):
    made = checklist(budget="5000")
    add(made["id"], "jam", "35")

    assert chat_actions.documents_tick_reply(USER, message, []) is None


def test_with_documents_chosen_buying_an_item_is_read_and_a_stranger_is_not():
    made = checklist(budget=None)
    milk = add(made["id"], "milk", "60")

    assert chat_actions.documents_tick_reply(USER, "I bought a car", []) is None
    assert chat_actions.documents_tick_reply(USER, "I bought milk", [])["text"].startswith("Ticked off: milk.")
    assert record(milk)["done"] is True
