"""Reading "show my total listwise / itemwise / in which list how much" from the user's own words.

Many of these are deliberately confusing: odd spellings, view words buried in other sentences, questions that
look like totals but are not, and records that merely contain the word "listwise". Words only, no model.
"""

import pytest

import tracker_parse
import tracker_view as view

LISTWISE = [
    "show my total listwise",
    "show my total list wise",
    "Show My Total LIST-WISE!",
    "show my totals lists wise",
    "listwise total",
    "list wise totals please",
    "total listwize",                                   # a typo for the z
    "show in which list how much I spent",
    "in which list did I spend how much",
    "which list has how much",
    "what list did I spend most on",
    "how much in each list",
    "how much did I spend per list",
    "total by list",
    "how much across all my lists",
    "how much in every list this week",
    "list by list totals",
    "what is the total in each of my lists",
    "please could you show me how much I spent in each of the lists",
    "hey, tell me the total for every list",
    "sum per list",
    "show them listwise",                               # "them" are the lists named before; the total is understood
    "give those list wise",
]

ITEMWISE = [
    "show my total itemwise",
    "item wise total please",
    "item-wise totals",
    "ITEMWISE TOTAL",
    "total per item",
    "total by category",
    "category wise total",
    "categorywise total",
    "how much on each item",
    "how much did I spend on every category",
    "which item cost how much",
    "item by item totals",
    "show my spending itemwise last month",
    "what is the sum per category",
]

BOTH = [
    "show my total listwise and itemwise",
    "listwise itemwise total",
    "item wise and list wise totals",
    "total list-wise, item-wise",
    "give me a table of my total",
    "show my total as a table",
    "break down my spending total",
    "break it down: how much did I spend this month",
    "show my total per list per item",
    "how much did I spend by list and by item",
    "total in each list and for each item",
]

# Questions that are NOT a total split, or not about totals at all: the other readers (or the chat) keep them
NOT_A_SPLIT_TOTAL = [
    "show my lists",
    "how many lists do I have",
    "which list is my budget in?",
    "which list are those in",                           # "those" counts only with a "-wise" word
    "what is in each list",                              # no total asked, only a look
    "list my items",
    "show the table of contents",
    "give me a table of tennis scores",                   # a table, but not of the user's totals
    "my budget per list is 500",                         # a statement
    "set the budget per list to 500",
    "delete the itemwise total",
    "tell me a story about each item",
    "how much is a table",                               # a total word, a table word: no opener of totals, no view
    "spent 300 on lunch listwise",                       # a record: it holds a number
    "bought 3 items itemwise",
    "total of 5 and 6 by list",
    "I like list wise sorting",
    "",
    "   ",
    "show my total",                                     # a plain total: handled as before, no view named
    "how much did I spend this month",
]


@pytest.mark.parametrize("message", LISTWISE)
def test_a_total_by_list_is_read_as_listwise(message):
    assert view.read(message) == view.LIST
    assert view.asks(message) is True
    assert tracker_parse.asks_for_total(message) is True


@pytest.mark.parametrize("message", ITEMWISE)
def test_a_total_by_item_is_read_as_itemwise(message):
    assert view.read(message) == view.ITEM
    assert view.asks(message) is True
    assert tracker_parse.asks_for_total(message) is True


@pytest.mark.parametrize("message", BOTH)
def test_both_splits_or_a_table_gives_both(message):
    assert view.read(message) == view.BOTH
    assert view.asks(message) is True


@pytest.mark.parametrize("message", NOT_A_SPLIT_TOTAL)
def test_things_that_only_look_like_it_are_not_a_split_total(message):
    assert view.asks(message) is False


def test_the_words_alone_are_read_but_do_not_make_a_question():
    # "which list is my budget in" names a list view, but asks nothing about totals: another reader answers it
    assert view.read("which list is my budget in?") == view.LIST
    assert view.asks("which list is my budget in?") is False
    assert view.read("show my lists") is None


@pytest.mark.parametrize("message, how", [
    ("in which list did I spend the most", "high"),
    ("which item cost the least", "low"),
    ("which category has the biggest total", "high"),
    ("show my total listwise, smallest first", "low"),
    ("top spending per list", "high"),
    ("lowest total per item", "low"),
    ("most and least spent per list", None),              # both words: no order guessed
    ("show my total listwise", None),
    ("my total per list", None),
])
def test_most_and_least_set_the_order(message, how):
    assert view.order(message) == how


@pytest.mark.parametrize("message, left", [
    ("total of groceries item wise", "total of groceries"),
    ("show my total listwise this month", "show my total this month"),
    ("per list how much on lunch", "how much on lunch"),
    ("how much in each list for milk", "how much in for milk"),
    ("break it down: groceries total", "groceries total"),
    ("total of groceries", "total of groceries"),
])
def test_the_view_words_are_taken_out_so_they_are_not_a_category(message, left):
    assert view.strip(message) == left


def test_a_period_with_a_number_is_not_a_logged_number():
    assert view.asks("show my total listwise for the last 7 days") is True
    assert view.asks("show my total listwise and I spent 7 on tea") is False


def test_a_view_word_does_not_make_a_plain_log_a_question():
    for message in ("lunch 300 itemwise", "300 rs milk per list", "paid 40 for tea each item"):
        assert view.asks(message) is False


def test_the_category_is_not_a_view_word_or_an_all_of_it_word():
    today = __import__("datetime").date(2026, 12, 10)

    for message in ("give me a table of my spending", "show my total of everything itemwise", "total of my expenses listwise"):
        found = tracker_parse.read_query(message, today, ["lunch", "milk"])
        assert found is not None and found["category"] is None, message

    assert tracker_parse.read_query("itemwise total for milk", today, ["lunch", "milk"])["category"] == "milk"
    assert tracker_parse.read_query("how much on each list for lunch this month", today, ["lunch"])["category"] == "lunch"


def test_a_category_called_spending_is_still_a_category_when_the_user_has_it():
    today = __import__("datetime").date(2026, 12, 10)

    assert tracker_parse.read_query("how much did I spend on spending", today, ["spending"])["category"] == "spending"
