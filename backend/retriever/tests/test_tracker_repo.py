"""Number records: saving, totals added by code, ownership, encryption."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text

import tracker_lists as lists
import tracker_repo as records
from database import Base, SessionLocal, engine, migrate_schema
from models import TrackerRecord

USER, OTHER, CHAT = "u1", "u2", "c1"
DAY = date(2026, 11, 20)


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


def save(amount="450", unit="", category="food", day=DAY, user=USER, chat=CHAT, record_id=None, **more):
    record_id = record_id or str(uuid.uuid4())
    done = records.save_record(user, record_id, Decimal(amount), unit, category, day, "m1", chat, **more)
    return record_id, done


def test_a_saved_record_comes_back_with_its_decimal_amount():
    record_id, done = save("450.50", "inr", "food")

    found = records.latest_in_conversation(USER, CHAT)

    assert done is True
    assert found == {
        "id": record_id, "amount": Decimal("450.50"), "unit": "inr", "category": "food", "date": DAY,
        "list_id": lists.default_list(USER)["id"],  # a record with no list goes into the default one
        "done": False, "detail": {},
    }


def test_saving_the_same_id_twice_keeps_one_record():
    record_id, first = save("450")
    _, second = save("999", record_id=record_id)

    assert (first, second) == (True, False)
    assert records.list_records(USER, None, None, None, 10)["total"] == 1
    assert records.latest_in_conversation(USER, CHAT)["amount"] == Decimal("450")


def test_amount_unit_and_category_are_encrypted_in_the_database():
    save("123.45", "kilometres", "secretcategory")

    with SessionLocal() as db:
        row = db.execute(text("SELECT amount, unit, category FROM tracker_records")).one()

    joined = "".join(row)
    assert "123.45" not in joined and "kilometres" not in joined and "secretcategory" not in joined


def test_totals_add_per_category_and_unit_inside_the_range_only():
    save("450", "", "food", date(2026, 11, 20))
    save("150.25", "", "food", date(2026, 11, 22))
    save("5", "km", "running", date(2026, 11, 21))
    save("999", "", "food", date(2026, 10, 1))  # outside the range
    save("777", "", "food", date(2026, 11, 21), user=OTHER)  # someone else's

    found = records.totals(USER, date(2026, 11, 1), date(2026, 11, 30))

    assert found == [
        {"category": "food", "unit": "", "total": Decimal("600.25"), "count": 2},
        {"category": "running", "unit": "km", "total": Decimal("5"), "count": 1},
    ]


def test_totals_keep_different_units_of_one_category_apart():
    save("10", "km", "running")
    save("30", "min", "running")

    found = records.totals(USER, DAY, DAY)

    assert [(t["unit"], t["total"]) for t in found] == [("km", Decimal("10")), ("min", Decimal("30"))]


def test_totals_can_be_limited_to_one_category():
    save("450", "", "food")
    save("5", "km", "running")

    found = records.totals(USER, DAY, DAY, "food")

    assert [t["category"] for t in found] == ["food"]


def test_update_changes_only_the_given_fields_and_refuses_another_users_record():
    record_id, _ = save("450", "inr", "food")

    changed = records.update_record(USER, record_id, amount=Decimal("350"))

    assert changed == {
        "id": record_id, "amount": Decimal("350"), "unit": "inr", "category": "food", "date": DAY,
        "list_id": lists.default_list(USER)["id"],
        "done": False, "detail": {},
    }
    assert records.update_record(OTHER, record_id, amount=Decimal("1")) is None
    assert records.update_record(USER, "missing", amount=Decimal("1")) is None
    assert records.latest_in_conversation(USER, CHAT)["amount"] == Decimal("350")


def test_latest_in_conversation_ignores_other_conversations_and_users():
    first, _ = save("1", chat=CHAT)
    save("2", chat="c2")
    save("3", user=OTHER)

    assert records.latest_in_conversation(USER, CHAT)["id"] == first
    assert records.latest_in_conversation(USER, "none") is None


def test_find_repeat_matches_same_values_within_ten_minutes_only():
    record_id, _ = save("450", "", "food")

    assert records.find_repeat(USER, CHAT, Decimal("450"), "", "food", DAY)["id"] == record_id
    assert records.find_repeat(USER, CHAT, Decimal("451"), "", "food", DAY) is None
    assert records.find_repeat(USER, CHAT, Decimal("450"), "", "food", date(2026, 11, 21)) is None
    assert records.find_repeat(USER, "c2", Decimal("450"), "", "food", DAY) is None
    assert records.find_repeat(OTHER, CHAT, Decimal("450"), "", "food", DAY) is None

    with SessionLocal() as db:
        db.query(TrackerRecord).update({"created_at": datetime.now(timezone.utc) - timedelta(minutes=11)})
        db.commit()

    assert records.find_repeat(USER, CHAT, Decimal("450"), "", "food", DAY) is None


def test_the_per_user_cap_stops_new_records(monkeypatch):
    monkeypatch.setattr(records, "MAX_RECORDS_PER_USER", 1)

    _, first = save("1")
    _, second = save("2")
    _, other = save("3", user=OTHER)

    assert (first, second, other) == (True, False, True)


def test_list_records_filters_by_dates_and_category_and_pages():
    save("1", "", "food", date(2026, 11, 18))
    save("2", "", "food", date(2026, 11, 20))
    save("3", "km", "running", date(2026, 11, 22))
    save("9", "", "food", date(2026, 11, 20), user=OTHER)

    everything = records.list_records(USER, None, None, None, 10)
    window = records.list_records(USER, date(2026, 11, 19), date(2026, 11, 30), None, 10)
    food = records.list_records(USER, None, None, "food", 10)
    first_page = records.list_records(USER, None, None, None, 2)

    assert [r["amount"] for r in everything["items"]] == [Decimal("3"), Decimal("2"), Decimal("1")]
    assert (everything["total"], everything["matched"]) == (3, 3)
    assert [r["amount"] for r in window["items"]] == [Decimal("3"), Decimal("2")]
    assert (window["total"], window["matched"]) == (3, 2)
    assert [r["category"] for r in food["items"]] == ["food", "food"]
    assert (len(first_page["items"]), first_page["matched"]) == (2, 3)


def test_delete_removes_only_the_users_own_record():
    record_id, _ = save("450")

    assert records.delete_record(OTHER, record_id) is False
    assert records.list_records(USER, None, None, None, 10)["total"] == 1
    assert records.delete_record(USER, record_id) is True
    assert records.delete_record(USER, record_id) is False
    assert records.list_records(USER, None, None, None, 10)["total"] == 0


def test_units_and_categories_list_each_value_once_for_this_user_only():
    save("1", "km", "running")
    save("2", "km", "walking")
    save("3", "", "food")
    save("4", "min", "reading", user=OTHER)

    assert records.units(USER) == ["km"]
    assert records.categories(USER) == ["food", "running", "walking"]


def test_a_page_save_with_replace_edits_the_same_record():
    record_id, _ = save("450", "inr", "food")

    _, edited = save("500", "usd", "dining", record_id=record_id, replace=True)
    _, other_users = save("1", record_id=record_id, user=OTHER, replace=True)

    assert edited is True and other_users is False
    found = records.list_records(USER, None, None, None, 10)["items"]
    assert [(r["amount"], r["unit"], r["category"]) for r in found] == [(Decimal("500"), "usd", "dining")]
