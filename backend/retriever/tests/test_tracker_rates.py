"""Rates between the user's units: said by the user, kept per user, used both ways."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

import tracker_lists
import tracker_rates
import tracker_repo
from database import SessionLocal
from models import UnitRate

USER, OTHER = "u1", "u2"
D = Decimal


@pytest.fixture(autouse=True)
def database(session_factory):
    return session_factory


def rows(user=USER):
    with SessionLocal() as db:
        return db.query(UnitRate).filter(UnitRate.user_id == user).count()


def test_a_rate_works_in_both_directions():
    assert tracker_rates.set_rate(USER, D("1"), "INR", D("1.6"), "Rs")

    rates = tracker_rates.table(USER)

    assert tracker_rates.convert(D("160"), "Rs", "INR", rates) == D("100")
    assert tracker_rates.convert(D("100"), "INR", "Rs", rates) == D("160")


def test_a_rate_between_bigger_amounts_is_worked_out():
    assert tracker_rates.set_rate(USER, D("100"), "USD", D("13000"), "Rs")

    assert tracker_rates.convert(D("2"), "usd", "rs", tracker_rates.table(USER)) == D("260")


def test_units_are_compared_ignoring_case_and_spaces():
    tracker_rates.set_rate(USER, D("1"), "INR", D("1.6"), "Rs")

    assert tracker_rates.convert(D("160"), "  rS ", "inr", tracker_rates.table(USER)) == D("100")


def test_equal_or_missing_units_need_no_rate():
    assert tracker_rates.convert(D("5"), "Rs", "rs", {}) == D("5")
    assert tracker_rates.convert(D("5"), "", "INR", {}) == D("5")
    assert tracker_rates.convert(D("5"), "Rs", "", {}) == D("5")


def test_no_rate_is_none_and_a_chain_is_not_followed():
    tracker_rates.set_rate(USER, D("1"), "INR", D("1.6"), "Rs")
    tracker_rates.set_rate(USER, D("1"), "USD", D("83"), "INR")
    rates = tracker_rates.table(USER)

    assert tracker_rates.convert(D("5"), "EUR", "INR", rates) is None
    assert tracker_rates.convert(D("5"), "USD", "Rs", rates) is None  # USD to INR to Rs is not followed


def test_saying_a_rate_again_replaces_it_even_the_other_way_round():
    tracker_rates.set_rate(USER, D("1"), "INR", D("1.6"), "Rs")
    tracker_rates.set_rate(USER, D("1"), "INR", D("1.7"), "Rs")

    assert rows() == 1 and tracker_rates.table(USER)[("inr", "rs")] == D("1.7")

    tracker_rates.set_rate(USER, D("1"), "Rs", D("0.5"), "INR")

    assert rows() == 1
    assert tracker_rates.table(USER)[("rs", "inr")] == D("0.5") and tracker_rates.table(USER)[("inr", "rs")] == D("2")


@pytest.mark.parametrize("a, unit_a, b, unit_b", [
    ("0", "INR", "1.6", "Rs"),
    ("1", "INR", "0", "Rs"),
    ("-1", "INR", "1.6", "Rs"),
    ("NaN", "INR", "1.6", "Rs"),
    ("Infinity", "INR", "1.6", "Rs"),
    ("1", "INR", "1.6", "inr"),          # the same unit
    ("1", "", "1.6", "Rs"),              # no unit
    ("1", "INR", "1.6", ""),
    ("1", "x" * 13, "1.6", "Rs"),        # too long
    ("0.001", "INR", "500000000000", "Rs"),   # an absurd rate
    ("1", "INR", "0.000000000001", "Rs"),
])
def test_a_rate_that_is_not_sensible_is_refused_and_nothing_is_saved(a, unit_a, b, unit_b):
    assert tracker_rates.set_rate(USER, D(a), unit_a, D(b), unit_b) is False
    assert rows() == 0


def test_at_the_cap_a_new_pair_is_refused_but_an_old_one_can_be_changed():
    for number in range(tracker_rates.MAX_RATES_PER_USER):
        assert tracker_rates.set_rate(USER, D("1"), f"a{number}", D("2"), f"b{number}")

    assert tracker_rates.set_rate(USER, D("1"), "extra", D("2"), "other") is False
    assert tracker_rates.set_rate(USER, D("1"), "a0", D("3"), "b0") is True
    assert rows() == tracker_rates.MAX_RATES_PER_USER


def test_one_users_rates_are_never_used_for_another():
    tracker_rates.set_rate(USER, D("1"), "INR", D("1.6"), "Rs")

    assert tracker_rates.table(OTHER) == {}
    assert tracker_rates.convert(D("160"), "Rs", "INR", tracker_rates.table(OTHER)) is None
    assert tracker_rates.set_rate(OTHER, D("1"), "INR", D("2"), "Rs") and rows(USER) == 1 and rows(OTHER) == 1
    assert tracker_rates.table(USER)[("inr", "rs")] == D("1.6")


def test_units_in_use_are_the_budget_and_record_units_in_lower_case():
    made = tracker_lists.create_list(USER, "Groceries", "spending")
    tracker_lists.write_budget(USER, made["id"], "5000", "INR")
    tracker_repo.save_record(USER, str(uuid.uuid4()), D("60"), "Rs", "milk", date(2026, 12, 5), "m", "c", list_id=made["id"])
    tracker_repo.save_record(USER, str(uuid.uuid4()), D("9"), "", "tea", date(2026, 12, 5), "m", "c", list_id=made["id"])
    other = tracker_lists.create_list(OTHER, "Trip", "spending")
    tracker_repo.save_record(OTHER, str(uuid.uuid4()), D("1"), "EUR", "map", date(2026, 12, 5), "m", "c", list_id=other["id"])

    assert tracker_rates.units_in_use(USER) == {"inr", "rs"}
