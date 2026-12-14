"""A budget on a tracker list: stored on the list, everything else worked out from the records."""

import uuid
from datetime import date
from decimal import Decimal

import tracker_budget
import tracker_lists
import tracker_rates
import tracker_repo
from test_tracker_service import OTHER, USER, fresh_database  # noqa: F401

DAY = date(2026, 12, 5)


def make_list(name="Groceries", checklist=False, kind="spending", user=USER):
    return tracker_lists.create_list(user, name, kind, checklist=checklist)


def add(list_id, category="milk", amount="60", unit="", user=USER):
    record_id = str(uuid.uuid4())
    assert tracker_repo.save_record(user, record_id, Decimal(amount), unit, category, DAY, "m", "c", list_id=list_id)
    return record_id


def budgeted(budget="5000", unit="", **kwargs):
    made = make_list(**kwargs)
    assert tracker_budget.set_budget(USER, made["id"], Decimal(budget), unit)
    return made


# ---------- Spent and remaining ----------

def test_a_plain_list_counts_every_record_as_spent():
    made = budgeted()
    add(made["id"], "rice", "300")
    add(made["id"], "oil", "200")

    found = tracker_budget.status(USER, made["id"])

    assert (found["budget"], found["spent"], found["remaining"], found["over"]) == ("5000", "500", "4500", False)
    assert found["items"] == []  # only a checklist shows its items


def test_a_checklist_counts_only_ticked_items_and_shows_the_rest_as_planned():
    made = budgeted(checklist=True)
    milk, eggs, tea = add(made["id"], "milk", "60"), add(made["id"], "eggs", "40"), add(made["id"], "tea", "100")
    tracker_repo.set_done(USER, milk, True)
    tracker_repo.set_done(USER, eggs, True)

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["planned"], found["remaining"]) == ("100", "100", "4900")
    assert {item["name"]: item["done"] for item in found["items"]} == {"milk": True, "eggs": True, "tea": False}
    assert tea in {item["id"] for item in found["items"]}


def test_unticking_gives_the_amount_back_and_ticking_twice_counts_once():
    made = budgeted(checklist=True)
    milk = add(made["id"], "milk", "60")

    tracker_repo.set_done(USER, milk, True)
    tracker_repo.set_done(USER, milk, True)
    assert tracker_budget.status(USER, made["id"])["spent"] == "60"

    tracker_repo.set_done(USER, milk, False)
    found = tracker_budget.status(USER, made["id"])
    assert (found["spent"], found["planned"], found["remaining"]) == ("0", "60", "5000")


def test_an_item_with_no_price_yet_counts_for_nothing_and_is_not_planned():
    made = budgeted(checklist=True)
    bread = add(made["id"], "bread", "0")
    tracker_repo.set_done(USER, bread, True)

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["planned"]) == ("0", "0")
    assert found["items"][0]["amount"] == "0"


def test_over_budget_reports_over_and_the_sentence_says_over_by():
    made = budgeted(budget="5000")
    add(made["id"], "tv", "5300")

    found = tracker_budget.status(USER, made["id"])

    assert (found["remaining"], found["over"]) == ("-300", True)
    assert "over budget by 300" in tracker_budget.sentence(found)
    assert "-" not in tracker_budget.sentence(found)


def test_items_still_to_buy_that_would_pass_the_budget_are_said_in_the_sentence():
    made = budgeted(budget="100", checklist=True)
    add(made["id"], "milk", "60")
    add(made["id"], "tv", "90")

    found = tracker_budget.status(USER, made["id"])

    assert found["over"] is False and found["spent"] == "0" and found["planned"] == "150"
    assert "would go over the budget by 50" in tracker_budget.sentence(found)


def test_items_still_to_buy_that_fit_the_budget_add_no_warning():
    made = budgeted(budget="100", checklist=True)
    add(made["id"], "milk", "60")

    assert "would go over" not in tracker_budget.sentence(tracker_budget.status(USER, made["id"]))


def test_ticking_the_items_turns_the_warning_into_over_budget():
    made = budgeted(budget="100", checklist=True)
    milk, tv = add(made["id"], "milk", "60"), add(made["id"], "tv", "90")
    tracker_repo.set_done(USER, milk, True)
    tracker_repo.set_done(USER, tv, True)

    text = tracker_budget.sentence(tracker_budget.status(USER, made["id"]))

    assert "over budget by 50" in text and "would go over" not in text


def test_exactly_spent_is_not_over():
    made = budgeted(budget="500")
    add(made["id"], "tv", "500")

    found = tracker_budget.status(USER, made["id"])

    assert (found["remaining"], found["over"]) == ("0", False)
    assert tracker_budget.sentence(found) == "Groceries: 0 left of 500."


def test_the_sentence_shows_what_is_left_with_thousands_separators():
    made = budgeted()
    add(made["id"], "rice", "3800")

    assert tracker_budget.sentence(tracker_budget.status(USER, made["id"])) == "Groceries: 1,200 left of 5,000."


def test_the_sentence_carries_the_unit():
    made = budgeted(unit="Rs")
    add(made["id"], "rice", "3800", unit="Rs")

    assert tracker_budget.sentence(tracker_budget.status(USER, made["id"])) == "Groceries: 1,200 Rs left of 5,000 Rs."


# ---------- Units ----------

def test_records_in_another_unit_are_left_out_and_counted_in_skipped():
    made = budgeted(unit="Rs")
    add(made["id"], "rice", "300", unit="Rs")
    add(made["id"], "gift", "20", unit="USD")
    add(made["id"], "oil", "100", unit="")  # no unit: counts as the budget's unit

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["skipped"], found["unit"]) == ("400", 1, "Rs")
    assert (found["missing"], found["converted"]) == (["USD"], [])  # no rate was given for USD


def test_a_budget_with_no_unit_counts_every_record():
    made = budgeted(unit="")
    add(made["id"], "rice", "300", unit="Rs")
    add(made["id"], "oil", "100", unit="")

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["skipped"]) == ("400", 0)


# ---------- Setting, clearing and who may ----------

def test_set_budget_refuses_zero_negative_and_not_a_number():
    made = make_list()

    for bad in (Decimal("0"), Decimal("-5"), Decimal("NaN"), Decimal("Infinity"), Decimal("1e15")):
        assert tracker_budget.set_budget(USER, made["id"], bad, "") is None

    assert tracker_budget.status(USER, made["id"]) is None


def test_a_workout_list_cannot_have_a_budget():
    gym = make_list("Gym", kind="workout")

    assert tracker_budget.set_budget(USER, gym["id"], Decimal("100"), "") is None


def test_another_users_list_is_not_found_for_set_clear_and_status():
    mine = budgeted()

    assert tracker_budget.set_budget(OTHER, mine["id"], Decimal("1"), "") is None
    assert tracker_budget.clear_budget(OTHER, mine["id"]) is False
    assert tracker_budget.status(OTHER, mine["id"]) is None
    assert tracker_budget.status(USER, mine["id"])["budget"] == "5000"  # untouched


def test_a_list_with_no_budget_has_no_status():
    assert tracker_budget.status(USER, make_list()["id"]) is None


def test_changing_the_budget_keeps_the_records():
    made = budgeted(budget="5000")
    add(made["id"], "rice", "300")

    tracker_budget.set_budget(USER, made["id"], Decimal("6000"), "")

    found = tracker_budget.status(USER, made["id"])
    assert (found["budget"], found["spent"], found["remaining"]) == ("6000", "300", "5700")


def test_clear_budget_keeps_the_list_and_its_records():
    made = budgeted()
    add(made["id"], "rice", "300")

    assert tracker_budget.clear_budget(USER, made["id"]) is True

    assert tracker_budget.status(USER, made["id"]) is None
    assert tracker_lists.get_list(USER, made["id"])["budget"] == ""
    assert tracker_repo.list_records(USER, None, None, None, 10, list_id=made["id"])["matched"] == 1


def test_clearing_the_list_leaves_the_budget_with_spent_zero():
    made = budgeted()
    add(made["id"], "rice", "300")
    tracker_lists.clear_list(USER, made["id"])

    found = tracker_budget.status(USER, made["id"])

    assert (found["budget"], found["spent"], found["remaining"]) == ("5000", "0", "5000")


def test_a_deleted_list_has_no_status():
    made = budgeted()
    tracker_lists.delete_list(USER, made["id"])

    assert tracker_budget.status(USER, made["id"]) is None


def test_the_list_item_carries_the_budget_and_its_unit():
    made = budgeted(budget="5000", unit="Rs")

    found = tracker_lists.get_list(USER, made["id"])

    assert (found["budget"], found["budget_unit"]) == ("5000", "Rs")
    assert make_list("Trips")["budget"] == ""


# ---------- Converting with the user's rates ----------

def test_a_record_in_another_unit_is_converted_with_the_users_rate():
    made = budgeted(unit="INR")
    add(made["id"], "rice", "160", unit="Rs")
    tracker_rates.set_rate(USER, Decimal("1"), "INR", Decimal("1.6"), "Rs")

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["remaining"], found["skipped"]) == ("100", "4900", 0)
    assert (found["converted"], found["missing"]) == (["Rs"], [])
    assert tracker_budget.sentence(found) == "Groceries: 4,900 INR left of 5,000 INR. Converted from Rs."


def test_the_rate_may_have_been_said_the_other_way_round():
    made = budgeted(unit="INR")
    add(made["id"], "rice", "160", unit="Rs")
    tracker_rates.set_rate(USER, Decimal("1"), "Rs", Decimal("0.625"), "INR")

    assert tracker_budget.status(USER, made["id"])["spent"] == "100"


def test_with_no_rate_the_record_is_left_out_and_the_reply_asks_for_one():
    made = budgeted(unit="INR")
    add(made["id"], "rice", "160", unit="Rs")

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["skipped"], found["missing"]) == ("0", 1, ["Rs"])
    assert tracker_budget.sentence(found) == (
        "Groceries: 5,000 INR left of 5,000 INR. Not counted yet (no rate): Rs. "
        "Tell me the rate, for example: 1 INR = 1.6 Rs."
    )


def test_a_converted_amount_is_rounded_to_two_decimals_half_up():
    made = budgeted(unit="INR")
    add(made["id"], "pen", "1", unit="Rs")      # 0.625 -> 0.63
    add(made["id"], "ink", "10", unit="Rs")     # 6.25
    tracker_rates.set_rate(USER, Decimal("1"), "INR", Decimal("1.6"), "Rs")

    assert tracker_budget.status(USER, made["id"])["spent"] == "6.88"


def test_the_same_unit_in_another_case_needs_no_rate():
    made = budgeted(unit="Rs")
    add(made["id"], "rice", "300", unit="rs")

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["converted"], found["missing"]) == ("300", [], [])


def test_rates_from_another_user_are_never_used():
    made = budgeted(unit="INR")
    add(made["id"], "rice", "160", unit="Rs")
    tracker_rates.set_rate(OTHER, Decimal("1"), "INR", Decimal("1.6"), "Rs")

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["missing"]) == ("0", ["Rs"])


def test_on_a_checklist_planned_and_ticked_items_are_both_converted():
    made = budgeted(unit="INR", checklist=True)
    milk, tea = add(made["id"], "milk", "160", unit="Rs"), add(made["id"], "tea", "80", unit="Rs")
    tracker_rates.set_rate(USER, Decimal("1"), "INR", Decimal("1.6"), "Rs")

    before = tracker_budget.status(USER, made["id"])
    assert (before["spent"], before["planned"]) == ("0", "150")

    tracker_repo.set_done(USER, milk, True)
    after = tracker_budget.status(USER, made["id"])

    assert (after["spent"], after["planned"], after["remaining"]) == ("100", "50", "4900")
    assert {item["name"]: item["unit"] for item in after["items"]} == {"milk": "Rs", "tea": "Rs"}
    assert tea in {item["id"] for item in after["items"]}


def test_an_unticked_item_with_no_rate_asks_for_one_but_is_not_a_skipped_spend():
    made = budgeted(unit="INR", checklist=True)
    add(made["id"], "milk", "160", unit="Rs")

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["planned"], found["skipped"], found["missing"]) == ("0", "0", 0, ["Rs"])


def test_an_item_with_no_price_in_another_unit_needs_no_rate():
    made = budgeted(unit="INR", checklist=True)
    bread = add(made["id"], "bread", "0", unit="Rs")
    tracker_repo.set_done(USER, bread, True)

    found = tracker_budget.status(USER, made["id"])

    assert (found["spent"], found["skipped"], found["missing"]) == ("0", 0, [])


def test_money_has_separators_and_no_trailing_zeros():
    assert tracker_budget.money(Decimal("5000"), "") == "5,000"
    assert tracker_budget.money(Decimal("1234.50"), "Rs") == "1,234.5 Rs"
    assert tracker_budget.money(Decimal("0"), "") == "0"
