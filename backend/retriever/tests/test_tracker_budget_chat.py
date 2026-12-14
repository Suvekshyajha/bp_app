"""A budget set, changed, removed or asked about in chat, read by code (no model call)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

import tracker_budget
import tracker_budget_chat as budget_chat
import tracker_lists
import tracker_rates
import tracker_repo
from test_fact_approval import USER, ask, proposed  # noqa: F401
from test_tracker_turn import done_of, tracker  # noqa: F401

DAY = date(2026, 12, 5)
OTHER = "u2"


@pytest.fixture(autouse=True)
def database(session_factory):
    """An empty database for every test here, the turn tests included."""

    return session_factory


def groceries(name="Groceries", kind="spending", checklist=False, user=USER):
    return tracker_lists.create_list(user, name, kind, checklist=checklist)


def add(list_id, category="milk", amount="60", unit="", user=USER):
    assert tracker_repo.save_record(user, str(uuid.uuid4()), Decimal(amount), unit, category, DAY, "m", "c", list_id=list_id)


def said(message, history=None, user=USER):
    return budget_chat.reply(user, message, history or [])


def asked(first, question):
    """The history after the bot asked `question` about the user's `first` message."""

    return [{"role": "user", "content": first}, {"role": "assistant", "content": question}]


def budget_of(list_id, user=USER):
    return (tracker_lists.get_list(user, list_id) or {}).get("budget", "")


# ---------- Setting ----------

def test_a_budget_is_set_and_a_card_is_asked_for():
    made = groceries()

    found = said("my groceries budget is 5000")

    assert found == {"text": "Groceries budget set to 5,000.", "list_ids": [made["id"]]}
    assert tracker_budget.status(USER, made["id"])["budget"] == "5000"


@pytest.mark.parametrize("message", [
    "set the groceries budget to 5,000",
    "set a budget of 5000 for groceries",
    "groceries budget 5000",
    "5000 budget for groceries",
    "budget for groceries is 5000",
    "Please make the Groceries budget 5000.",
    "can you set the groceries budget to 5000?",
])
def test_the_ways_of_saying_it(message):
    made = groceries()

    found = said(message)

    assert found["list_ids"] == [made["id"]] and budget_of(made["id"]) == "5000"


def test_a_number_in_the_list_name_is_not_the_budget():
    made = groceries("Trip 2026")

    said("set the trip 2026 budget to 3000")

    assert budget_of(made["id"]) == "3000"


def test_the_unit_comes_from_the_users_words():
    made = groceries()

    assert said("set the groceries budget to 5000 Rs")["text"] == "Groceries budget set to 5,000 Rs."
    assert tracker_lists.get_list(USER, made["id"])["budget_unit"] == "Rs"


def test_without_a_unit_the_units_of_the_lists_records_are_used():
    made = groceries()
    add(made["id"], "rice", "300", unit="Rs")

    assert said("my groceries budget is 5000")["text"] == "Groceries budget set to 5,000 Rs."


def test_changing_it_says_so_and_keeps_the_unit():
    made = groceries()
    said("set the groceries budget to 5000 Rs")

    found = said("change the groceries budget to 6000")

    assert found["text"] == "Groceries budget changed to 6,000 Rs."
    assert (budget_of(made["id"]), tracker_lists.get_list(USER, made["id"])["budget_unit"]) == ("6000", "Rs")


# ---------- Asking for what is missing ----------

def test_no_list_named_asks_which_and_the_answer_finishes_it():
    made = groceries()

    first = said("set the budget to 5000")
    assert first == {"text": budget_chat.WHICH_LIST, "list_ids": []} and budget_of(made["id"]) == ""

    second = said("groceries", asked("set the budget to 5000", budget_chat.WHICH_LIST))

    assert second["text"] == "Groceries budget set to 5,000." and budget_of(made["id"]) == "5000"


def test_a_list_but_no_amount_asks_how_much_and_the_answer_finishes_it():
    made = groceries()
    question = budget_chat.HOW_MUCH.format(name="Groceries")

    assert said("set the groceries budget") == {"text": question, "list_ids": []}
    assert said("groceries budget")["text"] == question

    answered = said("5,000 Rs", asked("set the groceries budget", question))

    assert answered["text"] == "Groceries budget set to 5,000 Rs." and budget_of(made["id"]) == "5000"


@pytest.mark.parametrize("message, amount", [
    ("set the groceries budget to 5k", "5000"), ("my groceries budget is 20k", "20000"), ("my groceries budget is 1.5k", "1500"),
    ("my groceries budget is 2 lakh", "200000"), ("my groceries budget is five thousand", "5000"),
    ("my groceries budget is 5,000", "5000"), ("my groceries budget is 1 crore", "10000000"),
])
def test_numbers_with_a_size_word_are_read(message, amount):
    made = groceries()

    said(message)

    assert budget_of(made["id"]) == amount


def test_a_k_in_a_bare_answer_is_read_too():
    made = groceries()
    question = budget_chat.HOW_MUCH.format(name="Groceries")

    assert said("20k", asked("set the groceries budget", question))["text"] == "Groceries budget set to 20,000."
    assert budget_of(made["id"]) == "20000"
    assert budget_chat.read_number_answer("2 lakh")[0] == Decimal(200000)


@pytest.mark.parametrize("message", [
    "my budget for groceries is 5000", "my budget for the groceries list is 5000", "budget for grocery is 5000",
    "set my budget for groceries to 5000", "budget for groceries: 5000", "my budget for groceries is 5k",
])
def test_the_list_may_come_after_the_word_budget(message):
    made = groceries()

    said(message)

    assert budget_of(made["id"]) == "5000"


def test_a_singular_or_plural_list_name_is_the_list():
    default = tracker_lists.default_list(USER)  # the list "Expenses"

    found = said("my budget for expense is 15000")

    assert found == {"text": "Expenses budget set to 15,000.", "list_ids": [default["id"]]}
    assert budget_of(default["id"]) == "15000"


def test_a_number_inside_the_words_before_the_verb_is_not_the_budget():
    made = groceries()

    said("my budget for groceries for 3 months is 5000")

    assert budget_of(made["id"]) == "5000"


def test_a_budget_for_a_list_that_does_not_exist_asks_which_and_saves_nothing():
    made = groceries()

    named = budget_chat.NO_NAMED.format(name="holidays", title="Holidays")

    assert said("my budget for holidays is 5000") == {"text": named, "list_ids": []}
    assert budget_of(made["id"]) == ""


def test_the_k_amount_survives_the_question_about_which_list():
    default = tracker_lists.default_list(USER)

    assert said("set the budget to 20k") == {"text": budget_chat.WHICH_LIST, "list_ids": []}

    finished = said("for expense", asked("set the budget to 20k", budget_chat.WHICH_LIST))

    assert finished["text"] == "Expenses budget set to 20,000." and budget_of(default["id"]) == "20000"


def test_an_answer_that_names_no_list_gets_the_list_names_and_is_not_left_to_the_model():
    groceries()

    found = said("for holidays", asked("set the budget to 5000", budget_chat.WHICH_LIST))

    assert found["list_ids"] == [] and "Groceries" in found["text"] and found["text"].startswith("I found no list")


def test_an_answer_that_is_not_an_answer_is_left_to_ordinary_chat():
    groceries()
    question = budget_chat.HOW_MUCH.format(name="Groceries")

    assert said("what is the weather like", asked("set the groceries budget", question)) is None
    assert said("thanks", asked("set the budget to 5000", budget_chat.WHICH_LIST)) is None


def test_cancelling_an_answer_changes_nothing():
    made = groceries()
    question = budget_chat.HOW_MUCH.format(name="Groceries")

    assert said("never mind", asked("set the groceries budget", question))["text"] == budget_chat.CANCELLED
    assert said("cancel", asked("set the budget to 5000", budget_chat.WHICH_LIST))["text"] == budget_chat.CANCELLED
    assert budget_of(made["id"]) == ""


# ---------- Amounts that are refused ----------

@pytest.mark.parametrize("message", [
    "set the groceries budget to 0", "set the groceries budget to -5", "my groceries budget is 5000000000000000",
])
def test_zero_negative_and_huge_budgets_are_refused_and_nothing_is_saved(message):
    made = groceries()

    assert said(message) == {"text": budget_chat.BAD_AMOUNT, "list_ids": []}
    assert budget_of(made["id"]) == ""


def test_a_bad_answer_to_how_much_is_refused_too():
    made = groceries()
    question = budget_chat.HOW_MUCH.format(name="Groceries")

    for answer in ("0", "-5", "it's -5"):
        assert said(answer, asked("groceries budget", question))["text"] == budget_chat.BAD_AMOUNT

    assert budget_of(made["id"]) == ""


def test_a_workout_list_cannot_have_a_budget():
    gym = groceries("Gym", kind="workout")

    assert said("set the gym budget to 500") == {"text": budget_chat.ONLY_SPENDING, "list_ids": []}
    assert budget_of(gym["id"]) == ""


# ---------- Removing and asking ----------

def test_removing_it_keeps_the_list_and_asks_for_no_card():
    made = groceries()
    add(made["id"], "rice", "300")
    said("my groceries budget is 5000")

    assert said("remove the groceries budget") == {"text": "Removed the Groceries budget.", "list_ids": []}
    assert budget_of(made["id"]) == "" and tracker_repo.list_records(USER, None, None, None, 10)["matched"] == 1


def test_removing_a_budget_that_is_not_there_says_so():
    groceries()

    assert said("delete the groceries budget")["text"] == "Groceries has no budget."


def test_a_question_shows_where_it_stands_and_never_changes_it():
    made = groceries()
    said("my groceries budget is 5000")
    add(made["id"], "rice", "300")

    found = said("how much is left in my groceries budget?")

    assert found == {"text": "Groceries: 4,700 left of 5,000.", "list_ids": [made["id"]]}
    assert said("how do I remove the groceries budget?")["text"].startswith("To remove it, say:")
    assert budget_of(made["id"]) == "5000"


def test_asking_about_a_list_with_no_budget_says_how_to_set_one():
    groceries()

    assert said("what is my groceries budget?")["text"].startswith("Groceries has no budget yet.")


# ---------- What is not about a budget ----------

@pytest.mark.parametrize("message", [
    "change my password to 12345",
    "the budget meeting is at 5",
    "my groceries budget is too high, I spent 300 on milk",
    "I want to stay within my budget this month",
    "I spent 300 on groceries",
    "hello",
])
def test_ordinary_talk_is_left_alone(message):
    made = groceries()

    assert said(message) is None and budget_of(made["id"]) == ""


def test_another_users_list_is_never_touched():
    theirs = groceries(user=OTHER)

    found = said("my groceries budget is 5000")  # USER has no Groceries list

    assert found["text"] == budget_chat.NO_NAMED.format(name="groceries", title="Groceries")
    assert budget_of(theirs["id"], user=OTHER) == ""


def test_concerns_is_true_for_a_budget_and_for_the_answer_to_our_questions():
    assert budget_chat.concerns("my groceries budget is 5000", [])
    assert budget_chat.concerns("groceries", asked("x", budget_chat.WHICH_LIST))
    assert budget_chat.concerns("5000", asked("x", budget_chat.HOW_MUCH.format(name="Trip")))
    assert not budget_chat.concerns("hello", [])
    assert not budget_chat.concerns("groceries", asked("x", "Which list?"))


# ---------- Rates ----------

def inr_budget_with_rupee_rice():
    """A Groceries budget of 5000 INR and 160 Rs of rice that cannot be counted yet."""

    made = groceries()
    said("set the groceries budget to 5000 INR")
    add(made["id"], "rice", "160", unit="Rs")

    return made


def test_a_rate_is_saved_and_the_budget_it_affects_is_shown():
    made = inr_budget_with_rupee_rice()

    found = said("1 INR = 1.6 Rs")

    assert found == {
        "text": "Saved: 1 INR = 1.6 Rs. Groceries: 4,900 INR left of 5,000 INR. Converted from Rs.",
        "list_ids": [made["id"]],
    }


@pytest.mark.parametrize("message", [
    "1 inr is 1.6 rs", "rate: 1 INR = 1.6 Rs.", "inr = 1.6 rs", "1.6 rs = 1 inr", "100 INR = 160 Rs", "The rate is 1 INR equals 1.6 Rs",
])
def test_the_ways_of_saying_a_rate(message):
    made = inr_budget_with_rupee_rice()

    said(message)

    assert tracker_budget.status(USER, made["id"])["spent"] == "100"


def test_a_rate_with_no_budget_in_those_units_just_says_it_was_saved():
    made = groceries()
    add(made["id"], "rice", "160", unit="Rs")
    add(made["id"], "tea", "5", unit="INR")

    assert said("1 INR = 1.6 Rs") == {"text": "Saved: 1 INR = 1.6 Rs.", "list_ids": []}


def test_a_new_rate_replaces_the_old_one():
    made = inr_budget_with_rupee_rice()
    said("1 INR = 1.6 Rs")

    said("1 INR = 2 Rs")

    assert tracker_budget.status(USER, made["id"])["spent"] == "80"


@pytest.mark.parametrize("message", ["1 INR = 0 Rs", "-1 INR = 1.6 Rs", "1 INR = 1 inr"])
def test_a_rate_that_is_not_sensible_is_refused(message):
    inr_budget_with_rupee_rice()

    assert said(message) == {"text": budget_chat.BAD_RATE, "list_ids": []}
    assert tracker_rates.table(USER) == {}


@pytest.mark.parametrize("message", [
    "1 lunch is 300 rs",      # "lunch" is not a unit
    "2 kg is 4 lb",           # neither unit is in use
    "1 usd = 130 eur",        # known currencies, but neither is in use
    "what is 2 plus 2",
    "my password is 12345",
])
def test_talk_that_only_looks_like_a_rate_is_left_alone(message):
    inr_budget_with_rupee_rice()

    assert said(message) is None and tracker_rates.table(USER) == {}


def test_a_known_currency_is_accepted_when_the_other_unit_is_in_use():
    inr_budget_with_rupee_rice()

    assert said("1 usd = 130 rs")["text"].startswith("Saved: 1 usd = 130 rs.")


def test_concerns_is_true_for_a_rate():
    assert budget_chat.concerns("1 INR = 1.6 Rs", [])
    assert not budget_chat.concerns("what is 2 plus 2", [])


# ---------- Through the real turn ----------

def say(message):
    return done_of(ask(message)).answer


def test_in_a_chat_a_budget_is_not_taken_for_an_expense(tracker):  # noqa: F811
    made = groceries()

    assert say("my groceries budget is 5000") == "Groceries budget set to 5,000."
    assert budget_of(made["id"]) == "5000"
    assert tracker_repo.list_records(USER, None, None, None, 10)["matched"] == 0


def test_in_a_chat_the_questions_and_answers_join_up(tracker):  # noqa: F811
    made = groceries()

    assert say("set the budget to 5000") == budget_chat.WHICH_LIST
    assert say("groceries") == "Groceries budget set to 5,000."
    assert budget_of(made["id"]) == "5000"


def test_in_a_chat_a_rate_is_saved_and_not_taken_for_an_expense(tracker):  # noqa: F811
    made = groceries()
    say("set the groceries budget to 5000 INR")
    add(made["id"], "rice", "160", unit="Rs")

    assert say("1 INR = 1.6 Rs") == "Saved: 1 INR = 1.6 Rs. Groceries: 4,900 INR left of 5,000 INR. Converted from Rs."
    assert tracker_repo.list_records(USER, None, None, None, 10)["matched"] == 1


def test_in_a_chat_removing_a_budget_is_not_a_deletion_of_records(tracker):  # noqa: F811
    made = groceries()
    add(made["id"], "rice", "300")
    say("my groceries budget is 5000")

    assert say("remove the groceries budget") == "Removed the Groceries budget."
    assert tracker_repo.list_records(USER, None, None, None, 10)["matched"] == 1


def test_in_a_chat_a_budget_for_a_list_is_not_taken_for_an_expense(tracker):  # noqa: F811
    reply = say("my budget for expense is 15000")

    assert reply == "Expenses budget set to 15,000."
    assert tracker_repo.list_records(USER, None, None, None, 100)["items"] == []


# ---------- Questions, odd numbers, several budgets in one message, and documents chosen ----------

@pytest.mark.parametrize("message", ["my groceries budget is abc", "set the groceries budget to abc", "my groceries budget is xyz."])
def test_a_budget_that_is_not_a_number_is_refused_and_nothing_is_saved(message):
    made = groceries()

    assert said(message) == {"text": budget_chat.BAD_AMOUNT, "list_ids": []}
    assert budget_of(made["id"]) == ""


@pytest.mark.parametrize("message", ["my groceries budget is high", "my groceries budget is too high this month"])
def test_speaking_about_a_budget_is_not_an_order(message):
    made = groceries()

    assert said(message) is None and budget_of(made["id"]) == ""


@pytest.mark.parametrize("message", [
    "How should I remove my groceries budget?", "how do I remove the groceries budget", "How can I delete my groceries budget?",
])
def test_how_to_remove_is_explained_and_nothing_is_removed(message):
    made = groceries()
    tracker_lists.write_budget(USER, made["id"], "5000", "")

    found = said(message)

    assert found == {"text": "To remove it, say: remove the groceries budget.", "list_ids": []}
    assert budget_of(made["id"]) == "5000"


def test_how_to_set_one_is_explained():
    made = groceries()

    found = said("How do I set my groceries budget?")

    assert "my groceries budget is 5000" in found["text"] and "remove the groceries budget" in found["text"]
    assert budget_of(made["id"]) == ""


def test_a_should_question_asks_first_and_a_yes_sets_it():
    made = groceries()
    tracker_lists.write_budget(USER, made["id"], "5000", "")
    question = budget_chat.CONFIRM.format(name="Groceries", money="8,000")

    first = said("Should my groceries budget be 8000?")

    assert first == {"text": question, "list_ids": []} and budget_of(made["id"]) == "5000"
    assert budget_chat.concerns("yes", asked("Should my groceries budget be 8000?", question))

    done = said("yes", asked("Should my groceries budget be 8000?", question))

    assert done == {"text": "Groceries budget changed to 8,000.", "list_ids": [made["id"]]} and budget_of(made["id"]) == "8000"


def test_a_no_to_the_should_question_changes_nothing():
    made = groceries()
    tracker_lists.write_budget(USER, made["id"], "5000", "")
    question = budget_chat.CONFIRM.format(name="Groceries", money="8,000")

    assert said("no", asked("Should my groceries budget be 8000?", question))["text"] == budget_chat.CANCELLED
    assert budget_of(made["id"]) == "5000"


def test_can_you_set_it_is_still_an_order():
    made = groceries()

    said("Can you set my groceries budget to 8000?")

    assert budget_of(made["id"]) == "8000"


def test_two_budgets_in_one_message_are_both_set():
    food, court = groceries("Food"), groceries("Food court")

    found = said("My food court budget is 800. My food budget is 300.")

    assert budget_of(court["id"]) == "800" and budget_of(food["id"]) == "300"
    assert sorted(found["list_ids"]) == sorted([food["id"], court["id"]])


def test_a_budget_for_a_list_that_is_not_made_yet_says_so():
    groceries("Food court")

    found = said("My food budget is 300.")

    assert found == {"text": budget_chat.NO_NAMED.format(name="food", title="Food"), "list_ids": []}


def test_a_word_like_monthly_is_not_taken_for_a_list_name():
    groceries()

    assert said("my monthly budget is 5000") == {"text": budget_chat.WHICH_LIST, "list_ids": []}


@pytest.mark.parametrize("message, talks", [
    ("My budget is too high this month, I spent 300 on lunch", True),
    ("I went over budget again", True),
    ("I spent 3000 on a budget hotel", False),
    ("spent 300 on lunch", False),
])
def test_only_talks_is_true_for_talk_about_a_budget(message, talks):
    assert budget_chat.only_talks(message) is talks


def test_with_documents_chosen_only_an_order_about_a_budget_is_read():
    groceries()

    assert budget_chat.is_command(USER, "my groceries budget is 7000", [])
    assert budget_chat.is_command(USER, "My budget for this is 5000", [])
    assert not budget_chat.is_command(USER, "what is the budget in this document?", [])
    assert not budget_chat.is_command(USER, "my budget for this is 5000, is that enough?", [])
    assert not budget_chat.is_command(USER, "summarize the budget section", [])


def test_with_documents_chosen_an_order_still_sets_the_budget_and_answers():
    made = groceries()

    found = said("my groceries budget is 7000")

    assert found == {"text": "Groceries budget set to 7,000.", "list_ids": [made["id"]]} and budget_of(made["id"]) == "7000"
