"""The Expense Tracker calls over a real in-process gRPC server."""

import asyncio
import uuid
from datetime import date, timedelta
from decimal import Decimal

import grpc
import pytest

import chat_pb2
import chat_pb2_grpc
import tracker_repo
from database import Base, engine, migrate_schema
from main import HistoryServicer

USER, OTHER = "u1", "u2"


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


def item(amount="450", unit="", category="lunch", day="2026-12-05", user=USER, record_id=None):
    return chat_pb2.RecordItem(
        user_id=user, id=record_id or str(uuid.uuid4()), amount=amount, unit=unit, category=category, entry_date=day,
    )


def call(work):
    """Run `work(stub)` against the real servicer."""

    async def run():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                return await work(chat_pb2_grpc.HistoryServiceStub(channel))
        finally:
            await server.stop(None)

    return asyncio.run(run())


def test_save_list_totals_and_delete_over_grpc():
    first, second = item("450", "", "lunch", "2026-12-05"), item("300.5", "", "lunch", "2026-12-06")

    async def work(stub):
        saved = await stub.SaveRecord(first)
        await stub.SaveRecord(second)
        await stub.SaveRecord(item("5", "km", "ran", "2026-12-06"))

        listed = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=10))
        only = await stub.ListRecords(chat_pb2.ListRecordsRequest(
            user_id=USER, date_from="2026-12-06", date_to="2026-12-06", category="lunch", limit=10,
        ))
        sums = await stub.RecordTotals(chat_pb2.RecordTotalsRequest(user_id=USER, date_from="2026-12-01", date_to="2026-12-31"))
        gone = await stub.DeleteRecord(chat_pb2.RecordIdRequest(user_id=USER, id=first.id))
        left = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=10))

        return saved, listed, only, sums, gone, left

    saved, listed, only, sums, gone, left = call(work)

    assert (saved.id, saved.amount, saved.category, saved.entry_date) == (first.id, "450", "lunch", "2026-12-05")
    assert [(r.amount, r.category) for r in listed.items] == [("5", "ran"), ("300.5", "lunch"), ("450", "lunch")]
    assert (listed.total, listed.matched) == (3, 3)
    assert [(r.amount, r.entry_date) for r in only.items] == [("300.5", "2026-12-06")] and only.matched == 1
    assert [(t.category, t.unit, t.total, t.count) for t in sums.totals] == [
        ("lunch", "", "750.5", 2), ("ran", "km", "5", 1),
    ]
    assert gone.deleted is True
    assert [r.amount for r in left.items] == ["5", "300.5"]


def test_saving_the_same_id_again_edits_the_record():
    record = item("450")

    async def work(stub):
        await stub.SaveRecord(record)
        await stub.SaveRecord(item("500", "inr", "dinner", "2026-12-04", record_id=record.id))
        return (await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=10))).items

    items = call(work)

    assert [(r.amount, r.unit, r.category, r.entry_date) for r in items] == [("500", "inr", "dinner", "2026-12-04")]


def test_values_are_tidied_on_the_way_in():
    async def work(stub):
        return await stub.SaveRecord(item("1,200", " KM ", "  #Eating   Out ", "2026-12-05"))

    saved = call(work)

    assert (saved.amount, saved.unit, saved.category) == ("1200", "km", "eating out")


@pytest.mark.parametrize("change", [
    {"amount": "-5"}, {"amount": "0"}, {"amount": "1.234"}, {"amount": "abc"}, {"amount": ""},
    {"unit": "u" * 21}, {"category": ""}, {"category": "   "}, {"category": "c" * 41},
    {"day": (date.today() + timedelta(days=3)).isoformat()}, {"day": "1800-01-01"}, {"day": "not a day"}, {"day": ""},
])
def test_a_bad_amount_unit_or_date_is_invalid_argument(change):
    async def work(stub):
        try:
            await stub.SaveRecord(item(**change))
        except grpc.aio.AioRpcError as error:
            return error.code()

    assert call(work) == grpc.StatusCode.INVALID_ARGUMENT
    assert tracker_repo.list_records(USER, None, None, None, 10)["items"] == []


def test_a_user_id_is_required_and_a_bad_filter_date_is_invalid():
    async def work(stub):
        codes = []

        for request, method in (
            (chat_pb2.ListRecordsRequest(limit=5), stub.ListRecords),
            (chat_pb2.ListRecordsRequest(user_id=USER, date_from="nope", limit=5), stub.ListRecords),
            (chat_pb2.RecordTotalsRequest(user_id=USER, date_from="2026-12-01", date_to="nope"), stub.RecordTotals),
            (chat_pb2.RecordIdRequest(id="x"), stub.DeleteRecord),
        ):
            try:
                await method(request)
            except grpc.aio.AioRpcError as error:
                codes.append(error.code())

        return codes

    assert call(work) == [grpc.StatusCode.INVALID_ARGUMENT] * 4


def test_one_user_cannot_see_change_or_delete_anothers_record():
    mine = item("450")

    async def work(stub):
        await stub.SaveRecord(mine)
        theirs = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=OTHER, limit=10))
        totals = await stub.RecordTotals(chat_pb2.RecordTotalsRequest(user_id=OTHER, date_from="2026-12-01", date_to="2026-12-31"))
        edit = None
        try:
            await stub.SaveRecord(item("1", record_id=mine.id, user=OTHER))
        except grpc.aio.AioRpcError as error:
            edit = error.code()
        gone = await stub.DeleteRecord(chat_pb2.RecordIdRequest(user_id=OTHER, id=mine.id))
        return theirs, totals, edit, gone

    theirs, totals, edit, gone = call(work)

    assert list(theirs.items) == [] and theirs.total == 0 and list(totals.totals) == []
    assert edit == grpc.StatusCode.NOT_FOUND and gone.deleted is False
    assert [r["amount"] for r in tracker_repo.list_records(USER, None, None, None, 10)["items"]] == [Decimal("450")]


def test_a_full_list_is_resource_exhausted(monkeypatch):
    monkeypatch.setattr(tracker_repo, "MAX_RECORDS_PER_USER", 1)

    async def work(stub):
        await stub.SaveRecord(item("1"))
        try:
            await stub.SaveRecord(item("2"))
        except grpc.aio.AioRpcError as error:
            return error.code()

    assert call(work) == grpc.StatusCode.RESOURCE_EXHAUSTED


def test_the_units_the_user_has_used_come_back_for_suggestions():
    async def work(stub):
        await stub.SaveRecord(item("5", "km", "ran"))
        await stub.SaveRecord(item("5", "", "x"))
        await stub.SaveRecord(item("5", "inr", "y", user=OTHER))
        return await stub.RecordUnits(chat_pb2.RecordUnitsRequest(user_id=USER))

    assert list(call(work).units) == ["km"]
