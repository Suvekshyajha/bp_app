"""The tracker list calls over a real in-process gRPC server."""

import uuid

import grpc
import pytest

import chat_pb2
import tracker_lists
import tracker_repo
from test_tracker_service import OTHER, USER, call, fresh_database, item  # noqa: F401


def named(name, kind="spending", user=USER, list_id=""):
    return chat_pb2.TrackerListItem(user_id=user, id=list_id, name=name, kind=kind)


def code(error):
    return error.value.code()


def test_a_new_user_gets_the_default_list_and_can_add_more():
    async def work(stub):
        first = await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))
        made = await stub.CreateTrackerList(named("Groceries"))
        workout = await stub.CreateTrackerList(named("Gym", "workout"))
        after = await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))
        return first, made, workout, after

    first, made, workout, after = call(work)

    assert [(x.name, x.kind, x.is_default) for x in first.lists] == [("Expenses", "spending", True)]
    assert (made.name, made.kind, made.is_default, made.count) == ("Groceries", "spending", False, 0)
    assert workout.kind == "workout"
    assert [x.name for x in after.lists] == ["Expenses", "Groceries", "Gym"]


@pytest.mark.parametrize("name, kind", [("", "spending"), ("x" * 41, "spending"), ("Gym", "other"), ("   ", "workout")])
def test_an_invalid_name_or_kind_is_invalid_argument(name, kind):
    async def work(stub):
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.CreateTrackerList(named(name, kind))
        return code(error)

    assert call(work) == grpc.StatusCode.INVALID_ARGUMENT


def test_rename_and_delete_a_list_and_another_user_gets_not_found():
    async def work(stub):
        made = await stub.CreateTrackerList(named("Groceries"))
        renamed = await stub.RenameTrackerList(named("Food shop", list_id=made.id))

        with pytest.raises(grpc.aio.AioRpcError) as foreign:
            await stub.RenameTrackerList(named("Mine", user=OTHER, list_id=made.id))
        with pytest.raises(grpc.aio.AioRpcError) as foreign_delete:
            await stub.DeleteTrackerList(chat_pb2.RecordIdRequest(user_id=OTHER, id=made.id))

        gone = await stub.DeleteTrackerList(chat_pb2.RecordIdRequest(user_id=USER, id=made.id))
        again = None

        with pytest.raises(grpc.aio.AioRpcError) as missing:
            await stub.DeleteTrackerList(chat_pb2.RecordIdRequest(user_id=USER, id=made.id))

        return renamed.name, code(foreign), code(foreign_delete), gone.deleted, code(missing)

    assert call(work) == ("Food shop", grpc.StatusCode.NOT_FOUND, grpc.StatusCode.NOT_FOUND, True, grpc.StatusCode.NOT_FOUND)


def test_the_default_list_can_be_cleared_and_deleted_but_not_renamed_to_a_taken_name():
    async def work(stub):
        lists = await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))
        default = lists.lists[0]
        await stub.CreateTrackerList(named("Groceries"))
        made = [x for x in (await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))).lists if x.name == "Groceries"][0]

        with pytest.raises(grpc.aio.AioRpcError) as taken:
            await stub.RenameTrackerList(named("expenses", list_id=made.id))
        with pytest.raises(grpc.aio.AioRpcError) as stranger:
            await stub.ClearTrackerList(chat_pb2.RecordIdRequest(user_id="someone-else", id=default.id))

        cleared = await stub.ClearTrackerList(chat_pb2.RecordIdRequest(user_id=USER, id=default.id))
        deleted = await stub.DeleteTrackerList(chat_pb2.RecordIdRequest(user_id=USER, id=default.id))

        return code(taken), code(stranger), cleared.deleted, deleted.deleted

    assert call(work) == (grpc.StatusCode.ALREADY_EXISTS, grpc.StatusCode.NOT_FOUND, True, True)


def test_a_user_id_is_required():
    async def work(stub):
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=""))
        return code(error)

    assert call(work) == grpc.StatusCode.INVALID_ARGUMENT


def test_records_are_saved_listed_and_totalled_per_list():
    async def work(stub):
        groceries = await stub.CreateTrackerList(named("Groceries"))

        milk = item("60", "inr", "milk")
        milk.list_id = groceries.id
        saved = await stub.SaveRecord(milk)
        await stub.SaveRecord(item("450", "inr", "lunch"))  # no list: the default one

        everything = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=10))
        only = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=10, list_id=groceries.id))
        totals = await stub.RecordTotals(chat_pb2.RecordTotalsRequest(
            user_id=USER, date_from="2026-12-01", date_to="2026-12-31", list_id=groceries.id,
        ))
        lists = await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))

        return saved, everything, only, totals, lists, groceries

    saved, everything, only, totals, lists, groceries = call(work)

    assert saved.list_id == groceries.id
    assert len(everything.items) == 2 and {x.list_id for x in everything.items} >= {groceries.id}
    assert [(x.category, x.list_id) for x in only.items] == [("milk", groceries.id)]
    assert [(t.category, t.total, t.count) for t in totals.totals] == [("milk", "60", 1)]
    assert {x.name: x.count for x in lists.lists} == {"Expenses": 1, "Groceries": 1}


def test_a_record_for_a_list_that_is_not_the_users_is_not_found():
    async def work(stub):
        theirs = await stub.CreateTrackerList(named("Groceries", user=OTHER))
        record = item("60", "inr", "milk")
        record.list_id = theirs.id

        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.SaveRecord(record)

        return code(error)

    assert call(work) == grpc.StatusCode.NOT_FOUND
    assert tracker_repo.list_records(USER, None, None, None, 10)["total"] == 0


def test_a_list_id_that_is_not_an_id_is_not_found():
    async def work(stub):
        record = item("60", "inr", "milk")
        record.list_id = "nonsense"

        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.SaveRecord(record)

        return code(error)

    assert call(work) == grpc.StatusCode.NOT_FOUND


@pytest.mark.parametrize("kind", ["habit", "total", "average", "reading"])
def test_each_extra_kind_goes_through_the_chat_service_to_the_records_service(kind):
    async def work(stub):
        made = await stub.CreateTrackerList(named("My list", kind))
        listed = await stub.ListTrackerLists(chat_pb2.ListTrackerListsRequest(user_id=USER))
        return made, listed

    made, listed = call(work)

    assert (made.kind, made.checklist) == (kind, False)
    assert kind in [x.kind for x in listed.lists]


def checklist_for(kind):
    return ""


def test_a_switched_off_service_is_reported_as_failed_precondition_not_as_a_used_name(monkeypatch):
    import records_client

    real = records_client.call

    def refuse(method, request):
        if method == "CreateTrackerList":
            raise records_client.RecordsError(grpc.StatusCode.FAILED_PRECONDITION, "These list types are switched off.")

        return real(method, request)

    monkeypatch.setattr(records_client, "call", refuse)

    async def work(stub):
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.CreateTrackerList(named("Water", "total"))

        return error.value.code(), error.value.details()

    assert call(work) == (grpc.StatusCode.FAILED_PRECONDITION, "These list types are switched off.")


def test_the_page_is_told_why_a_record_does_not_fit_its_list_or_repeats_a_habit():
    async def work(stub):
        habits = await stub.CreateTrackerList(named("Habits", "habit"))
        water = await stub.CreateTrackerList(named("Water", "total"))
        outcomes = {}

        def attempt(amount, unit, category, list_id):
            record = item(amount, unit, category, "2026-12-05")
            record.list_id = list_id

            return record

        await stub.SaveRecord(attempt("1", "", "meditate", habits.id))

        for key, record in {
            "repeat": attempt("1", "", "Meditate", habits.id),
            "shape": attempt("3", "", "meditate", habits.id),
            "no_unit": attempt("500", "", "water", water.id),
        }.items():
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.SaveRecord(record)

            outcomes[key] = (error.value.code(), error.value.details())

        return outcomes

    outcomes = call(work)

    assert outcomes["repeat"] == (grpc.StatusCode.ALREADY_EXISTS, "That habit is already logged for that day.")
    assert outcomes["shape"][0] == grpc.StatusCode.FAILED_PRECONDITION and outcomes["shape"][1]
    assert outcomes["no_unit"][0] == grpc.StatusCode.FAILED_PRECONDITION and outcomes["no_unit"][1]


def test_a_chat_save_into_a_list_it_does_not_fit_just_saves_nothing(monkeypatch):
    import uuid
    from datetime import date
    from decimal import Decimal

    async def work(stub):
        return await stub.CreateTrackerList(named("Habits", "habit"))

    habits = call(work)

    saved = tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal("450"), "rs", "lunch", date(2026, 12, 5), "m", "c", list_id=habits.id)

    assert saved is False
