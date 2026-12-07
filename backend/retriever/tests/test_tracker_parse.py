"""Reading number records from a message by code: nothing is guessed."""

from datetime import date
from decimal import Decimal

import pytest

import journal_dates
import tracker_parse as parse

TODAY = date(2026, 12, 10)  # a Thursday


def item(amount="", unit="", category="", words=""):
    return {"amount": amount, "unit": unit, "category": category, "date_words": words}


# ---------- Does a message look like a log? ----------

@pytest.mark.parametrize("message", ["Spent 450 on lunch", "Ran 5 km in 28 min", "sorry, it was 350"])
def test_a_short_statement_with_a_number_may_be_a_log(message):
    assert parse.looks_like_log(message) is True


@pytest.mark.parametrize("message", [
    "what is 5 km in miles", "how much did I spend on food this week?", "Did I spend 450 on lunch?",
    "spent a lot on lunch", "", "x " * 101 + "5",
])
def test_questions_text_without_a_number_and_long_text_are_not_logs(message):
    assert parse.looks_like_log(message) is False


# ---------- Grounding: every value must be the user's own ----------

@pytest.mark.parametrize("amount, message, expected", [
    ("₹1,200", "paid ₹1,200 for rent", Decimal("1200")),
    ("450.50", "spent 450.50 on lunch", Decimal("450.50")),
    ("450", "spent 450 on lunch", Decimal("450")),
])
def test_amount_forms_that_are_read(amount, message, expected):
    records, missing = parse.ground([item(amount, "", message.split()[-1])], message, TODAY)

    assert missing == []
    assert [r["amount"] for r in records] == [expected]


@pytest.mark.parametrize("amount, message", [
    ("1.5k", "spent 1.5k on rent"),
    ("1.5", "spent 1.5k on rent"),  # the model dropped the k: still not the user's number
    ("four hundred", "spent four hundred on rent"),
    ("-20", "spent -20 on rent"),
    ("0", "spent 0 on rent"),
    ("1e9", "spent 1e9 on rent"),
    ("1000000001", "spent 1000000001 on rent"),
    ("1.234", "spent 1.234 on rent"),
    ("500", "spent 450 on rent"),  # a number the message does not contain
    ("", "spent on rent"),
])
def test_amount_forms_that_are_not_accepted_become_missing_amount(amount, message):
    records, missing = parse.ground([item(amount, "", "rent")], message, TODAY)

    assert records == []
    assert [m["field"] for m in missing] == ["amount"]


def test_a_category_the_model_invented_is_dropped_and_missing_is_reported():
    records, missing = parse.ground([item("450", "", "food")], "spent 450", TODAY)

    assert records == []
    assert missing == [{"field": "category", "amount": "450"}]


def test_a_unit_that_is_not_in_the_message_is_left_empty():
    records, _ = parse.ground([item("5", "km", "ran"), item("300", "inr", "coffee")], "Ran 5 km and spent 300 on coffee", TODAY)

    assert [(r["unit"], r["category"]) for r in records] == [("km", "ran"), ("", "coffee")]


def test_a_date_the_user_did_not_say_is_today_and_marked_assumed():
    records, _ = parse.ground([item("450", "", "lunch")], "Spent 450 on lunch", TODAY)

    assert (records[0]["date"], records[0]["date_assumed"]) == (TODAY, True)


def test_spoken_day_words_are_resolved_by_code():
    records, _ = parse.ground([item("450", "", "lunch", "yesterday")], "Spent 450 on lunch yesterday", TODAY)

    assert (records[0]["date"], records[0]["date_assumed"]) == (date(2026, 12, 9), False)


def test_day_words_that_are_not_in_the_message_are_ignored():
    records, _ = parse.ground([item("450", "", "lunch", "yesterday")], "Spent 450 on lunch", TODAY)

    assert (records[0]["date"], records[0]["date_assumed"]) == (TODAY, True)


def test_two_things_in_one_message_give_two_records_and_one_incomplete_item_is_reported():
    message = "Ran 5 km and spent 300 on coffee and paid 80"
    records, missing = parse.ground(
        [item("5", "km", "ran"), item("300", "", "coffee"), item("80", "", "")], message, TODAY,
    )

    assert [r["amount"] for r in records] == [Decimal("5"), Decimal("300")]
    assert missing == [{"field": "category", "amount": "80"}]


def test_the_category_is_tidied():
    records, _ = parse.ground([item("450", "", "#Eating  Out")], "spent 450 on #eating out", TODAY)

    assert records[0]["category"] == "eating out"


# ---------- Totals questions and corrections ----------

def test_period_in_reads_this_week_and_last_month():
    assert journal_dates.period_in("how much did I spend this week", TODAY) == (date(2026, 12, 7), TODAY)
    assert journal_dates.period_in("what did I spend last month", TODAY) == (date(2026, 11, 1), date(2026, 11, 30))
    assert journal_dates.period_in("how much did I spend", TODAY) is None


def test_a_total_question_gets_its_range_and_category():
    found = parse.read_query("How much did I spend on food this week?", TODAY, ["food", "running"])

    assert found == {"from": date(2026, 12, 7), "to": TODAY, "category": "food", "unit": None, "label": "this week"}


def test_a_total_question_without_a_category_totals_everything():
    found = parse.read_query("how much did I spend this month", TODAY, ["food"])

    assert (found["category"], found["label"]) == (None, "this month")


def test_a_category_never_logged_is_asked_about_not_ignored():
    found = parse.read_query("how much did I spend on gym last month", TODAY, ["food"])

    assert found["category"] == "gym"


def test_a_unit_the_user_has_used_narrows_a_total_question():
    found = parse.read_query("how many km did I run this month", TODAY, ["ran"], ["km"])

    assert (found["unit"], found["category"]) == ("km", None)


def test_without_a_period_the_total_covers_all_time():
    found = parse.read_query("how much did I spend on food", TODAY, ["food"])

    assert (found["label"], found["to"]) == ("all time", TODAY)


@pytest.mark.parametrize("message", ["Spent 450 on lunch", "what is 5 km in miles", "hello"])
def test_other_messages_are_not_total_questions(message):
    assert parse.read_query(message, TODAY, ["food"]) is None


@pytest.mark.parametrize("message", ["sorry, it was 350", "Actually 350", "I meant 350", "make that 350"])
def test_corrections_are_recognised(message):
    assert parse.is_correction(message) is True


@pytest.mark.parametrize("message", ["Ran 5 km", "Spent 450 on lunch", "no, 5 people came", "it was a lovely long run of 5 km this morning, felt great"])
def test_ordinary_logs_are_not_corrections(message):
    assert parse.is_correction(message) is False


# ---------- Fixed reply text ----------

def test_the_questions_name_only_the_amount_the_user_wrote():
    assert parse.question_for({"field": "category", "amount": "450"}) == "What was the 450 for?"
    assert parse.question_for({"field": "category", "amount": ""}) == "What was that for?"
    assert parse.question_for({"field": "amount", "amount": ""}) == "How much was it?"


def test_a_total_is_written_from_the_rows_with_separators():
    rows = [
        {"category": "food", "unit": "", "total": Decimal("1250.50"), "count": 2},
        {"category": "running", "unit": "km", "total": Decimal("5.00"), "count": 1},
    ]

    assert parse.total_sentence(rows, "this week") == (
        "Your totals for this week:\n- food: 1,250.5 (2 records)\n- running: 5 km (1 record)"
    )


def test_the_other_fixed_sentences():
    record = {"id": "r", "amount": Decimal("450"), "unit": "", "category": "lunch", "date": date(2026, 12, 9)}

    assert parse.no_records("this week") == "No records found for this week."
    assert parse.card_intro(1).startswith("Here is what I will save")
    assert "2 records" in parse.card_intro(2)
    assert "nothing was saved" in parse.nothing_to_correct().lower()
    assert "450" in parse.already_saved(record) and "lunch" in parse.already_saved(record)


# ---------- Corrections: only what the user states changes ----------

def test_a_correction_changes_only_the_fields_the_user_states():
    assert parse.ground_correction(item("350"), "sorry, it was 350", TODAY) == {"amount": Decimal("350")}
    assert parse.ground_correction(item("350", "", "dinner"), "make that 350 for dinner", TODAY) == {
        "amount": Decimal("350"), "category": "dinner",
    }
    assert parse.ground_correction(item("", "", "", "yesterday"), "no, yesterday", TODAY) == {"date": date(2026, 12, 9)}


def test_a_correction_never_takes_a_value_the_user_did_not_say():
    assert parse.ground_correction(item("500", "km", "food"), "sorry, it was 350", TODAY) == {}


def test_asks_for_total_is_decided_by_words_alone():
    assert parse.asks_for_total("How much did I spend this week?") is True
    assert parse.asks_for_total("Spent 450 on lunch") is False


def test_describe_names_the_amount_unit_category_and_day():
    record = {"amount": Decimal("450.00"), "unit": "inr", "category": "lunch", "date": date(2026, 12, 9)}

    assert parse.describe(record) == "450 inr lunch on 2026-12-09"


@pytest.mark.parametrize("message", [
    "how much?", "How many days are in a leap year?", "how much does a car cost", "how long is the Nile",
    "how many reports are there", "what is the total population of Nepal",
])
def test_a_general_how_much_question_is_not_a_question_about_the_users_records(message):
    assert parse.asks_for_total(message) is False
    assert parse.read_query(message, TODAY, ["food"]) is None


@pytest.mark.parametrize("message", [
    "How much did I spend on food this week?", "how many pages did I read last month",
    "how far did I run this month", "total km this month", "what's my total spending",
])
def test_a_question_about_my_spending_or_activity_is_one(message):
    assert parse.asks_for_total(message) is True


@pytest.mark.parametrize("typed, expected", [
    ("  #Dinner ", "dinner"), ("#Eating   Out", "eating out"), ("  KM ", "km"), ("##x", "x"),
])
def test_a_typed_category_or_unit_is_cleaned_the_same_way_as_in_the_browser(typed, expected):
    assert parse.clean_category(typed) == expected
    assert parse.clean_unit(typed) == expected


# ---------- Asking for the unit ----------

def test_a_record_without_a_unit_is_asked_about_when_a_unit_is_needed():
    records, missing = parse.ground([item("450", "", "lunch")], "Spent 450 on lunch", TODAY, need_unit=True)

    assert records == [] and missing == [{"field": "unit", "amount": "450", "count": 1}]


def test_a_unit_the_user_wrote_is_enough_and_so_is_skipping_it():
    given, none = parse.ground([item("450", "inr", "lunch")], "Spent 450 inr on lunch", TODAY, need_unit=True)
    skipped, ask = parse.ground([item("450", "", "lunch")], "Spent 450 on lunch", TODAY, need_unit=False)

    assert len(given) == 1 and none == [] and len(skipped) == 1 and ask == []


def test_a_missing_category_is_asked_before_a_missing_unit():
    _, missing = parse.ground([item("450", "", "")], "Spent 450", TODAY, need_unit=True)

    assert missing[0]["field"] == "category"


def test_the_unit_question_names_the_amount_and_offers_a_way_out():
    text = parse.question_for({"field": "unit", "amount": "450"})

    assert text.startswith("What unit is the 450 in?") and "no unit" in text


@pytest.mark.parametrize("answer", ["no unit", "No unit", "none", "no", "skip", "-", "n/a", "no unit."])
def test_these_answers_mean_no_unit(answer):
    assert parse.says_no_unit(answer) is True


@pytest.mark.parametrize("answer", ["inr", "km", "pages", "no units please I paid cash", ""])
def test_other_answers_are_not_no_unit(answer):
    assert parse.says_no_unit(answer) is False


# ---------- Recognising our own questions ----------

@pytest.mark.parametrize("text, kind", [
    (parse.question_for({"field": "amount", "amount": ""}), "amount"),
    (parse.question_for({"field": "category", "amount": "450"}), "category"),
    (parse.question_for({"field": "category", "amount": ""}), "category"),
    (parse.question_for({"field": "unit", "amount": "450"}), "unit"),
    (parse.which_record_text([{"amount": Decimal("450"), "unit": "", "category": "lunch", "date": TODAY}] * 2, "lunch"), "which"),
    (parse.change_what_text("lunch"), "what"),
    (parse.change_which_text(), "target"),
])
def test_our_own_questions_are_recognised(text, kind):
    assert parse.question_kind(text) == kind


@pytest.mark.parametrize("text", ["What was the weather like?", "How much was it worth?", "", "Sure, noted."])
def test_other_text_is_not_one_of_our_questions(text):
    assert parse.question_kind(text) is None


# ---------- Changing an older record ----------

@pytest.mark.parametrize("message", [
    "change my lunch to 500", "Update yesterday's coffee to 250", "please edit the run to 6 km", "fix my lunch expense",
])
def test_these_are_requests_to_change_a_record(message):
    assert parse.is_change_request(message) is True


@pytest.mark.parametrize("message", ["I will change my mind", "what can I change", "spent 450 on lunch"])
def test_other_messages_are_not(message):
    assert parse.is_change_request(message) is False


def test_which_record_is_read_from_the_users_own_words():
    found = parse.ground_target(
        {"target_category": "Lunch", "target_date_words": "yesterday"}, "change my lunch from yesterday to 500", TODAY,
    )

    assert found == {"category": "lunch", "day": date(2026, 12, 9)}


def test_a_target_word_the_user_did_not_write_is_dropped():
    found = parse.ground_target(
        {"target_category": "dinner", "target_date_words": "last friday"}, "change my lunch to 500", TODAY,
    )

    assert found == {"category": None, "day": None}


def test_the_which_record_list_names_the_records_and_how_to_pick_one():
    rows = [
        {"amount": Decimal("450"), "unit": "inr", "category": "lunch", "date": date(2026, 12, 9)},
        {"amount": Decimal("300"), "unit": "", "category": "lunch", "date": date(2026, 12, 5)},
    ]

    text = parse.which_record_text(rows, "lunch")

    assert "I found 2 lunch records" in text and "450 inr lunch on 2026-12-09" in text and "300 lunch on 2026-12-05" in text
    assert "Expense Tracker page" in text


def test_no_matching_record_says_nothing_was_changed():
    assert "lunch" in parse.no_record_to_change("lunch", None) and "Nothing was changed" in parse.no_record_to_change("lunch", None)
    assert "2026-12-09" in parse.no_record_to_change("lunch", date(2026, 12, 9))


# ---------- Lists of expenses ----------

LIST = "coffee 50\nlunch 200\ntaxi 120"


def test_a_short_list_with_numbers_on_several_lines_may_be_a_log():
    assert parse.looks_like_list(LIST) is True
    assert parse.looks_like_list("- coffee 50 inr\n- lunch 200 inr\n- taxi 120 inr") is True


@pytest.mark.parametrize("message", [
    "coffee 50", "", "my address\n12 Lake Road\nPokhara", "what did I buy?\ncoffee 50\nlunch 200",
    "\n".join(["line with a number 5"] * 200),
])
def test_other_text_is_not_a_list(message):
    assert parse.looks_like_list(message) is False


def test_a_list_can_hold_twenty_records_and_no_more():
    items = [item(str(n + 1), "inr", f"thing{n}") for n in range(25)]
    text = " ".join(f"{n + 1} inr thing{n}" for n in range(25))

    records, missing = parse.ground(items, text, TODAY)

    assert len(records) == 20 and missing == []


def test_every_item_without_a_unit_is_counted_and_the_first_is_named():
    items = [item("50", "", "coffee"), item("200", "inr", "lunch"), item("120", "", "taxi")]

    records, missing = parse.ground(items, "coffee 50, 200 inr lunch, taxi 120", TODAY, need_unit=True)

    assert missing == [{"field": "unit", "amount": "50", "count": 2}]
    assert [r["category"] for r in records] == ["lunch"]


def test_a_missing_category_is_asked_before_units_even_when_it_comes_later():
    items = [item("50", "", "coffee"), item("120", "", "")]

    _, missing = parse.ground(items, "coffee 50, taxi 120", TODAY, need_unit=True)

    assert missing[0]["field"] == "category"


def test_one_unit_question_covers_several_items():
    text = parse.question_for({"field": "unit", "amount": "50", "count": 2})

    assert parse.question_kind(text) == "unit_all" and "2 amounts" in text and "no unit" in text
    assert parse.question_kind(parse.question_for({"field": "unit", "amount": "50", "count": 1})) == "unit"


@pytest.mark.parametrize("question, amount", [
    (parse.question_for({"field": "category", "amount": "300"}), "300"),
    (parse.question_for({"field": "unit", "amount": "1,200"}), "1,200"),
    (parse.question_for({"field": "category", "amount": ""}), ""),
    (parse.question_for({"field": "unit", "amount": "50", "count": 3}), ""),
])
def test_the_amount_a_question_is_about_can_be_read_back(question, amount):
    assert parse.question_amount(question) == amount


def test_an_answer_is_put_next_to_the_item_it_is_about():
    category = parse.question_for({"field": "category", "amount": "300"})
    unit = parse.question_for({"field": "unit", "amount": "450"})

    assert parse.answer_phrase("category", category, "coffee") == "the 300 was for coffee"
    assert parse.answer_phrase("unit", unit, "inr") == "the 450 is in inr"
    assert parse.answer_phrase("unit_all", "", "inr") == "inr"
    assert parse.answer_phrase("what", "", "500") == "500"
