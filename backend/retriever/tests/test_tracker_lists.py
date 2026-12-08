"""Named lists (Groceries, Workouts): creating, finding, owning records, deleting."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

import tracker_lists as lists
import tracker_repo as records
from database import Base, SessionLocal, engine, migrate_schema

USER, OTHER = "u1", "u2"
DAY = date(2026, 11, 20)


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


def add(amount, category, list_id=None, user=USER):
    record_id = str(uuid.uuid4())
    assert records.save_record(user, record_id, Decimal(amount), "inr", category, DAY, "m", "c", list_id=list_id)
    return record_id


def test_a_new_user_has_the_default_expenses_list():
    found = lists.all_lists(USER)

    assert [(item["name"], item["kind"], item["is_default"], item["count"]) for item in found] == [
        ("Expenses", "spending", True, 0),
    ]


def test_the_default_list_is_made_once():
    lists.all_lists(USER)
    lists.all_lists(USER)

    assert len(lists.all_lists(USER)) == 1


def test_create_a_spending_and_a_workout_list():
    groceries = lists.create_list(USER, "Groceries", "spending")
    workouts = lists.create_list(USER, "Workouts", "workout")

    assert groceries["kind"] == "spending" and workouts["kind"] == "workout"
    assert [item["name"] for item in lists.all_lists(USER)] == ["Expenses", "Groceries", "Workouts"]


@pytest.mark.parametrize("name, kind", [
    ("", "spending"), ("   ", "spending"), ("x" * 41, "spending"), ("Gym", "tracker"), ("Gym", ""),
])
def test_an_invalid_name_or_kind_creates_nothing(name, kind):
    assert lists.create_list(USER, name, kind) is None
    assert len(lists.all_lists(USER)) == 1


def test_names_are_tidied_and_are_unique_ignoring_case():
    first = lists.create_list(USER, "  #Home   Groceries ", "spending")

    assert first["name"] == "Home Groceries"
    assert lists.create_list(USER, "home groceries", "spending") is None
    assert lists.create_list(USER, "expenses", "spending") is None  # the default one counts too
    assert lists.create_list(OTHER, "Home Groceries", "spending") is not None


def test_a_user_has_at_most_thirty_lists():
    for number in range(29):
        assert lists.create_list(USER, f"List {number}", "spending")

    assert lists.create_list(USER, "One too many", "spending") is None


def test_find_a_list_by_the_words_in_a_message():
    groceries = lists.create_list(USER, "Groceries", "spending")
    lists.create_list(USER, "Gym", "workout")

    assert lists.find_in_text(USER, "add milk 60 to groceries")["id"] == groceries["id"]
    assert lists.find_in_text(USER, "Add milk to my GROCERIES list")["id"] == groceries["id"]
    assert lists.find_in_text(USER, "spent 450 on lunch") is None
    assert lists.find_in_text(USER, "my grocery bill") is None  # whole names only, never a guess
    assert lists.find_in_text(OTHER, "add milk to groceries") is None


def test_the_longest_name_wins_when_two_are_named():
    lists.create_list(USER, "Home", "spending")
    long = lists.create_list(USER, "Home Groceries", "spending")

    assert lists.find_in_text(USER, "add milk to home groceries")["id"] == long["id"]


def test_a_record_belongs_to_a_list_and_old_records_to_the_default():
    groceries = lists.create_list(USER, "Groceries", "spending")
    old = add("450", "lunch")
    milk = add("60", "milk", groceries["id"])

    counts = {item["name"]: item["count"] for item in lists.all_lists(USER)}
    assert counts == {"Expenses": 1, "Groceries": 1}
    assert [r["id"] for r in records.list_records(USER, None, None, None, 10, list_id=groceries["id"])["items"]] == [milk]
    default = lists.default_list(USER)
    assert [r["id"] for r in records.list_records(USER, None, None, None, 10, list_id=default["id"])["items"]] == [old]
    assert len(records.list_records(USER, None, None, None, 10)["items"]) == 2


def test_records_saved_before_lists_existed_are_moved_into_the_default_list():
    record_id = add("450", "lunch")
    with SessionLocal() as db:
        db.execute(text("UPDATE tracker_records SET list_id = NULL"))
        db.commit()

    default = lists.default_list(USER)

    assert records.list_records(USER, None, None, None, 10, list_id=default["id"])["items"][0]["id"] == record_id


def test_a_record_cannot_be_put_in_another_users_list():
    theirs = lists.create_list(OTHER, "Groceries", "spending")

    assert records.save_record(USER, "r1", Decimal("5"), "", "milk", DAY, "m", "c", list_id=theirs["id"]) is False
    assert records.list_records(USER, None, None, None, 10)["total"] == 0


def test_rename_a_list():
    groceries = lists.create_list(USER, "Groceries", "spending")

    assert lists.rename_list(USER, groceries["id"], "Food shop")["name"] == "Food shop"
    assert lists.rename_list(USER, groceries["id"], "expenses") is None  # taken
    assert lists.rename_list(OTHER, groceries["id"], "Mine") is None


def test_deleting_the_default_passes_the_role_to_another_spending_list():
    default = lists.default_list(USER)
    shopping = lists.create_list(USER, "Shopping", "spending", True)
    lists.create_list(USER, "Gym", "workout")
    groceries = lists.create_list(USER, "Groceries", "spending")
    add("450", "lunch")

    assert lists.delete_list(USER, default["id"]) is True

    found = lists.all_lists(USER)
    assert [x["id"] for x in found if x["is_default"]] == [groceries["id"]]  # a plain list before a checklist
    assert shopping["id"] in [x["id"] for x in found]
    assert records.list_records(USER, None, None, None, 10)["items"] == []


def test_deleting_the_only_spending_list_makes_a_new_empty_one():
    default = lists.default_list(USER)
    lists.create_list(USER, "Gym", "workout")
    lists.rename_list(USER, default["id"], "Money")

    assert lists.delete_list(USER, default["id"]) is True

    assert [(x["name"], x["is_default"]) for x in lists.all_lists(USER)] == [("Expenses", True), ("Gym", False)]


def test_the_new_default_never_reuses_a_taken_name():
    default = lists.default_list(USER)
    lists.rename_list(USER, default["id"], "Money")
    lists.create_list(USER, "Expenses", "workout")

    lists.delete_list(USER, default["id"])

    assert lists.default_list(USER)["name"] == "Expenses 2"


def test_clearing_a_list_deletes_its_records_only_and_keeps_it():
    groceries = lists.create_list(USER, "Groceries", "spending")
    add("60", "milk", groceries["id"])
    keep = add("450", "lunch")

    assert lists.clear_list(OTHER, groceries["id"]) is False
    assert lists.clear_list(USER, groceries["id"]) is True

    assert [r["id"] for r in records.list_records(USER, None, None, None, 10)["items"]] == [keep]
    assert groceries["id"] in [x["id"] for x in lists.all_lists(USER)]


def test_deleting_a_list_deletes_its_records_and_only_those():
    groceries = lists.create_list(USER, "Groceries", "spending")
    add("60", "milk", groceries["id"])
    keep = add("450", "lunch")

    assert lists.delete_list(USER, groceries["id"]) is True

    assert [r["id"] for r in records.list_records(USER, None, None, None, 10)["items"]] == [keep]
    assert lists.delete_list(USER, groceries["id"]) is False


def test_another_user_cannot_delete_my_list():
    mine = lists.create_list(USER, "Groceries", "spending")
    add("60", "milk", mine["id"])

    assert lists.delete_list(OTHER, mine["id"]) is False
    assert records.list_records(USER, None, None, None, 10)["total"] == 1


def test_list_names_are_encrypted_at_rest():
    lists.create_list(USER, "Secret plans", "spending")

    with SessionLocal() as db:
        raw = [row[0] for row in db.execute(text("SELECT name FROM tracker_lists")).all()]

    assert raw and all("Secret plans" not in value and "Expenses" not in value for value in raw)


def test_the_new_record_columns_exist_after_the_schema_is_migrated():
    with SessionLocal() as db:
        db.execute(text("SELECT list_id, done, detail FROM tracker_records"))
