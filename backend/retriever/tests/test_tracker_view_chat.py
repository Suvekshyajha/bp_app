"""Totals split by list or by item, asked in chat: the whole turn, over the real records service.

The data is the same as in test_tracker_list_totals: Expenses (petrol 400), Groceries (bread 50, milk 60 + 70),
Lunch (sushi 500), all on 5 December 2026, and "today" is 10 December 2026.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest

import tracker_lists
import tracker_repo
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_list_totals import DAY, add, make, shop
from test_tracker_turn import done_of, tracker  # noqa: F401
from test_tracker_service import fresh_database  # noqa: F401

NOVEMBER = date(2026, 11, 20)

LIST_TABLE = (
    "Your totals by list (all time):\n\n"
    "| List | Total | Records |\n|---|---|---|\n"
    "| Expenses | 400 rs | 1 |\n| Groceries | 180 rs | 3 |\n| Lunch | 500 rs | 1 |\n"
    "| **All lists** | **1,080 rs** | **5** |"
)
ITEM_TABLE = (
    "Your totals by item (all time):\n\n"
    "| Item | List | Total | Records |\n|---|---|---|---|\n"
    "| petrol | Expenses | 400 rs | 1 |\n| bread | Groceries | 50 rs | 1 |\n"
    "| milk | Groceries | 130 rs | 2 |\n| sushi | Lunch | 500 rs | 1 |\n"
    "| **All items** |  | **1,080 rs** | **5** |"
)


def say(message):
    return done_of(ask(message)).answer


def rows_of(answer):
    """The body rows of the first table in an answer (no header, no final row), as lists of cell texts."""

    lines = answer.split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("|---")) + 1
    rows = []

    for line in lines[start:]:
        if not line.startswith("| "):
            break

        if "**" not in line:
            rows.append([cell.strip() for cell in line.strip("|").split("|")])

    return rows


# ---------- The two tables ----------

@pytest.mark.parametrize("message", [
    "show my total listwise",
    "show my total list wise",
    "show my totals list-wise",
    "Show My Total LISTWISE!!",
    "listwise total",
    "show in which list how much I spent",
    "how much in each list",
    "how much did I spend per list",
])
def test_listwise_in_any_wording_is_the_list_table(tracker, message):  # noqa: F811
    shop()

    assert say(message) == LIST_TABLE
    assert tracker[0] == []  # no model call: the words and the records service are enough


@pytest.mark.parametrize("message", [
    "show my total itemwise",
    "item wise total please",
    "item-wise totals",
    "total per item",
    "total by category",
    "how much did I spend on every category",
])
def test_itemwise_in_any_wording_is_the_item_table_with_the_list_of_each_item(tracker, message):  # noqa: F811
    shop()

    assert say(message) == ITEM_TABLE
    assert tracker[0] == []


@pytest.mark.parametrize("message", [
    "show my total listwise and itemwise",
    "listwise itemwise total",
    "item wise and list wise totals",
    "give me a table of my spending",
    "break it down: how much did I spend",
])
def test_both_or_a_table_gives_the_item_table_then_the_list_table(tracker, message):  # noqa: F811
    shop()

    answer = say(message)

    assert "By item:\n\n| Item | List | Total | Records |" in answer
    assert answer.endswith(LIST_TABLE.split("\n\n", 1)[1])
    assert "| petrol | Expenses | 400 rs | 1 |" in answer and "| **All lists** | **1,080 rs** | **5** |" in answer


# ---------- One list, some lists, or all ----------

def test_itemwise_for_one_list_shows_only_its_items(tracker):  # noqa: F811
    shop()

    answer = say("itemwise total of groceries")

    assert answer == (
        "Your totals by item (Groceries, all time):\n\n"
        "| Item | List | Total | Records |\n|---|---|---|---|\n"
        "| bread | Groceries | 50 rs | 1 |\n| milk | Groceries | 130 rs | 2 |\n"
        "| **All items** |  | **180 rs** | **3** |"
    )


@pytest.mark.parametrize("message", [
    "show me the total listwise for groceries and lunch",
    "listwise total of groceries and lunch",
    "how much in each list for groceries and lunch",
])
def test_listwise_for_two_lists_shows_only_those_and_adds_them(tracker, message):  # noqa: F811
    shop()

    answer = say(message)

    assert rows_of(answer) == [["Groceries", "180 rs", "3"], ["Lunch", "500 rs", "1"]]
    assert "petrol" not in answer and "Expenses" not in answer
    assert "| **All lists** | **680 rs** | **4** |" in answer
    assert answer.startswith("Your totals by list (Groceries and Lunch, all time):")


def test_the_lists_come_in_the_order_the_user_said_them(tracker):  # noqa: F811
    shop()

    assert [r[0] for r in rows_of(say("listwise total of lunch and groceries"))] == ["Lunch", "Groceries"]


def test_them_means_the_lists_named_last_and_the_view_is_new(tracker):  # noqa: F811
    shop()
    say("total the items in groceries and lunch")

    answer = say("show them listwise")

    assert [r[0] for r in rows_of(answer)] == ["Groceries", "Lunch"] and "Expenses" not in answer


def test_both_in_listwise_and_itemwise_both_is_about_the_views_not_earlier_lists(tracker):  # noqa: F811
    shop()
    say("total the items in groceries")  # a list named, so "both" could be mistaken for a reference

    answer = say("show my total listwise and itemwise both")

    assert "petrol" in answer and "Expenses" in answer and "sushi" in answer


def test_a_known_category_narrows_a_table(tracker):  # noqa: F811
    shop()

    answer = say("itemwise total for milk")

    assert rows_of(answer) == [["milk", "Groceries", "130 rs", "2"]]
    assert "| **All items** |  | **130 rs** | **2** |" in answer


def test_a_total_for_everything_is_not_a_category(tracker):  # noqa: F811
    shop()

    assert say("give me a table of my spending").startswith("Your totals (all time):")
    assert "No records found" not in say("show my total of everything listwise")


# ---------- Periods ----------

def test_a_period_limits_every_table_and_is_said_in_the_title(tracker):  # noqa: F811
    groceries = make("Groceries")
    add(groceries["id"], "milk", "60")  # 5 December
    tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal("45"), "rs", "milk", NOVEMBER, "m", "c", list_id=groceries["id"])

    # a list with nothing in the period is still a row (the default list is made with the first list)
    assert rows_of(say("show my total listwise this month")) == [["Expenses", "-", "0"], ["Groceries", "60 rs", "1"]]
    assert rows_of(say("show my total listwise last month")) == [["Expenses", "-", "0"], ["Groceries", "45 rs", "1"]]
    assert say("itemwise total this month").startswith("Your totals by item (this month):")
    assert say("show my total listwise last month").startswith("Your totals by list (last month):")


def test_a_period_with_nothing_says_so_in_the_usual_words(tracker):  # noqa: F811
    shop()

    assert say("show my total listwise last year") == "No records found for last year."
    assert say("itemwise total yesterday") == "No records found for yesterday."  # the records are from the 5th, today is the 10th


def test_a_plain_question_for_the_month_names_the_list_of_each_amount(tracker):  # noqa: F811
    shop()

    answer = say("how much did I spend this month")

    assert answer.startswith("Your totals (this month):\n\nBy item:")
    assert "| milk | Groceries | 130 rs | 2 |" in answer and "| Groceries | 180 rs | 3 |" in answer


def test_a_plain_question_with_only_one_list_is_answered_as_before(tracker):  # noqa: F811
    add(tracker_lists.default_list(USER)["id"], "lunch", "450")

    assert say("how much did I spend this month") == "Your totals for this month:\n- lunch: 450 rs (1 record)"


def test_a_plain_question_that_names_a_list_or_category_is_answered_as_before(tracker):  # noqa: F811
    shop()

    assert say("how much did I spend on groceries").startswith("Your totals for Groceries (all time):")
    assert say("how much did I spend on milk").startswith("Your totals for milk")


# ---------- Rows, ordering, units ----------

def test_a_list_with_no_records_is_a_row_in_the_list_table(tracker):  # noqa: F811
    shop()
    make("Empty list")

    assert ["Empty list", "-", "0"] in rows_of(say("show my total listwise"))
    assert "Empty list" not in say("show my total itemwise")


def test_the_most_puts_the_biggest_first_and_the_least_the_smallest(tracker):  # noqa: F811
    shop()

    assert [r[0] for r in rows_of(say("in which list did I spend the most"))] == ["Lunch", "Expenses", "Groceries"]
    assert [r[0] for r in rows_of(say("in which list did I spend the least"))] == ["Groceries", "Expenses", "Lunch"]
    assert [r[0] for r in rows_of(say("which item cost the most"))] == ["sushi", "petrol", "milk", "bread"]


def test_units_stay_apart_in_a_row_and_in_the_final_row(tracker):  # noqa: F811
    lunch = make("Lunch")
    add(lunch["id"], "coffee", "100", "rs")
    add(lunch["id"], "coffee", "5", "usd")
    add(lunch["id"], "tea", "20", "rs")

    answer = say("itemwise total")

    assert ["coffee", "Lunch", "100 rs; 5 usd", "2"] in rows_of(answer)
    assert "| **All items** |  | **120 rs; 5 usd** | **3** |" in answer


def test_a_unit_in_the_question_keeps_only_that_unit(tracker):  # noqa: F811
    lunch = make("Lunch")
    add(lunch["id"], "coffee", "100", "rs")
    add(lunch["id"], "coffee", "5", "usd")

    assert rows_of(say("show my total listwise in usd")) == [["Expenses", "-", "0"], ["Lunch", "5 usd", "1"]]


# ---------- Whose data, and what stays as it was ----------

def test_another_users_records_are_never_in_a_table(tracker):  # noqa: F811
    shop()
    theirs = tracker_lists.create_list("someone-else", "Secret list", "spending")
    add(theirs["id"], "hidden", "9999", user="someone-else")

    for message in ("show my total listwise", "show my total itemwise", "how much did I spend this month"):
        answer = say(message)
        assert "Secret list" not in answer and "hidden" not in answer and "9,999" not in answer


def test_browsing_a_list_and_counting_lists_still_work(tracker):  # noqa: F811
    shop()

    assert say("how many lists do I have").startswith("You have 3 lists:")
    assert say("show groceries").startswith("**Groceries**")
    assert say("show my lists").startswith("You have 3 lists:")


def test_a_total_by_list_is_not_taken_by_the_browser_of_lists(tracker):  # noqa: F811
    shop()

    answer = say("show me the total listwise for lunch")

    assert answer.startswith("Your totals by list (Lunch, all time):") and not answer.startswith("**Lunch**")


def test_a_record_that_only_contains_the_word_is_not_a_question(tracker):  # noqa: F811
    shop()

    for message in ("spent 300 on lunch listwise", "bought 3 items itemwise", "milk 60 per list"):
        assert "Your totals" not in say(message)


def test_a_question_about_a_budget_per_list_is_left_to_the_budget_reader(tracker):  # noqa: F811
    shop()

    assert "Your totals" not in say("my budget per list is 500")
    assert "Your totals" not in say("which list is my budget in?")


def test_names_with_markdown_cannot_break_the_table(tracker):  # noqa: F811
    odd = make("Fun | *Stuff*")
    add(odd["id"], "[link](http://x.test)", "10")

    answer = say("show my total itemwise")

    assert "| \\[link\\](http://x.test) | Fun \\| \\*Stuff\\* | 10 rs | 1 |" in answer
    assert "<" not in answer


def test_the_answer_is_saved_as_plain_text_for_the_chat_history(tracker):  # noqa: F811
    shop()

    events = ask("show my total listwise")

    assert done_of(events).answer == LIST_TABLE
    assert "".join(e.text for e in events if hasattr(e, "text")) == LIST_TABLE


# ---------- With the reading model switched on (as in production) ----------

@pytest.fixture
def model_reads(proposed, rewriter, monkeypatch):  # noqa: F811
    """The reading model is on, and it answers whatever the test sets."""

    import json

    import understand

    proposed.clear()
    monkeypatch.setattr(understand, "ENABLED", True)

    def reply(intent, **fields):
        rewriter.reply = json.dumps({"intent": intent, **fields})

    return reply


@pytest.mark.parametrize("intent", ["chat", "add", "show", "total", "journal_question"])
def test_a_split_total_is_read_by_the_rules_whatever_the_model_says(model_reads, tracker, intent):  # noqa: F811
    from test_tracker_turn import card_of

    shop()
    model_reads(intent, records=[{"item": "listwise", "amount": "5", "unit": "rs"}])

    events = ask("show my total listwise")

    assert done_of(events).answer == LIST_TABLE
    assert card_of(events) is None  # the model's made-up record is never offered
    assert tracker[0] == []


def test_an_ordinary_message_still_goes_through_the_model(model_reads, tracker):  # noqa: F811
    shop()
    model_reads("chat")

    assert "Your totals" not in say("tell me a joke about lists")
