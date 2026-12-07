"""Checklist lists (Groceries): items ticked off as bought, and a price that can wait."""

import uuid
from datetime import date
from decimal import Decimal

import grpc
import pytest

import chat_pb2
import tracker_lists
import tracker_parse
import tracker_repo
from test_tracker_lists_service import code, named  # noqa: F401
from test_tracker_service import OTHER, USER, call, fresh_database, item  # noqa: F401

DAY = date(2026, 12, 5)


def add(list_id, category="milk", amount="60", user=USER):
    record_id = str(uuid.uuid4())
    assert tracker_repo.save_record(user, record_id, Decimal(amount), "", category, DAY, "m", "c", list_id=list_id)
    return record_id


def checklist(user=USER):
    return tracker_lists.create_list(user, "Groceries", "spending", checklist=True)


# ---------- The list ----------

def test_a_spending_list_can_be_a_checklist_and_others_are_not():
    plain = tracker_lists.create_list(USER, "Trips", "spending")
    ticked = checklist()
    workout = tracker_lists.create_list(USER, "Gym", "workout", checklist=True)  # a workout is never a checklist

    assert (plain["checklist"], ticked["checklist"], workout["checklist"]) == (False, True, False)
    assert {x["name"]: x["checklist"] for x in tracker_lists.all_lists(USER)} == {
        "Expenses": False, "Trips": False, "Groceries": True, "Gym": False,
    }


# ---------- Ticking ----------

def test_a_record_starts_not_done_and_can_be_ticked_and_unticked():
    groceries = checklist()
    record_id = add(groceries["id"])

    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["done"] is False
    assert tracker_repo.set_done(USER, record_id, True)["done"] is True
    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["done"] is True
    assert tracker_repo.set_done(USER, record_id, False)["done"] is False


def test_only_the_owner_can_tick_a_record_and_a_missing_one_is_none():
    record_id = add(checklist()["id"])

    assert tracker_repo.set_done(OTHER, record_id, True) is None
    assert tracker_repo.set_done(USER, "missing", True) is None
    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["done"] is False


def test_editing_a_ticked_record_keeps_it_ticked():
    record_id = add(checklist()["id"])
    tracker_repo.set_done(USER, record_id, True)

    tracker_repo.update_record(USER, record_id, amount=Decimal("70"))
    tracker_repo.save_record(USER, record_id, Decimal("80"), "", "milk", DAY, "", "", replace=True)

    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["done"] is True


# ---------- A price that can wait ----------

def test_zero_is_a_price_only_where_the_caller_allows_it():
    assert tracker_parse.check_amount("0") is None
    assert tracker_parse.check_amount("0", allow_zero=True) == Decimal("0")
    assert tracker_parse.check_amount("0.00", allow_zero=True) == Decimal("0")
    assert tracker_parse.check_amount("-1", allow_zero=True) is None
    assert tracker_parse.check_amount("abc", allow_zero=True) is None


# ---------- Over gRPC ----------

def test_the_checklist_flag_goes_out_and_comes_back():
    async def work(stub):
        made = await stub.CreateTrackerList(chat_pb2.TrackerListItem(user_id=USER, name="Groceries", kind="spending", checklist=True))
        plain = await stub.CreateTrackerList(chat_pb2.TrackerListItem(user_id=USER, name="Trips", kind="spending"))
        listed = await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))
        return made, plain, listed

    made, plain, listed = call(work)

    assert made.checklist is True and plain.checklist is False
    assert {x.name: x.checklist for x in listed.lists} == {"Expenses": False, "Groceries": True, "Trips": False}


def test_ticking_over_grpc_and_another_user_gets_not_found():
    async def work(stub):
        groceries = await stub.CreateTrackerList(chat_pb2.TrackerListItem(user_id=USER, name="Groceries", kind="spending", checklist=True))
        record = item("60", "inr", "milk")
        record.list_id = groceries.id
        saved = await stub.SaveRecord(record)

        ticked = await stub.SetRecordDone(chat_pb2.SetRecordDoneRequest(user_id=USER, id=saved.id, done=True))
        listed = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=5, list_id=groceries.id))

        with pytest.raises(grpc.aio.AioRpcError) as foreign:
            await stub.SetRecordDone(chat_pb2.SetRecordDoneRequest(user_id=OTHER, id=saved.id, done=True))

        return saved, ticked, listed, code(foreign)

    saved, ticked, listed, foreign = call(work)

    assert saved.done is False and ticked.done is True
    assert [x.done for x in listed.items] == [True]
    assert foreign == grpc.StatusCode.NOT_FOUND


def test_a_zero_price_is_accepted_in_a_checklist_list_and_refused_elsewhere():
    async def work(stub):
        groceries = await stub.CreateTrackerList(chat_pb2.TrackerListItem(user_id=USER, name="Groceries", kind="spending", checklist=True))
        unpriced = item("0", "", "milk")
        unpriced.list_id = groceries.id
        accepted = await stub.SaveRecord(unpriced)

        with pytest.raises(grpc.aio.AioRpcError) as default_list:
            await stub.SaveRecord(item("0", "", "milk"))

        plain = await stub.CreateTrackerList(chat_pb2.TrackerListItem(user_id=USER, name="Trips", kind="spending"))
        elsewhere = item("0", "", "taxi")
        elsewhere.list_id = plain.id

        with pytest.raises(grpc.aio.AioRpcError) as plain_list:
            await stub.SaveRecord(elsewhere)

        return accepted, code(default_list), code(plain_list)

    accepted, default_list, plain_list = call(work)

    assert accepted.amount == "0"
    assert default_list == grpc.StatusCode.INVALID_ARGUMENT and plain_list == grpc.StatusCode.INVALID_ARGUMENT


def test_an_unpriced_item_adds_nothing_to_the_total_but_is_counted():
    groceries = checklist()
    add(groceries["id"], "milk", "0")
    add(groceries["id"], "bread", "40")

    totals = tracker_repo.totals(USER, date(2026, 1, 1), date(2026, 12, 31), list_id=groceries["id"])

    assert sorted((t["category"], t["total"], t["count"]) for t in totals) == [("bread", Decimal("40"), 1), ("milk", Decimal("0"), 1)]
