"""The extra list kinds (habit, total, average, reading): the switch and what each kind accepts."""

import uuid
from datetime import datetime, timedelta, timezone

import grpc
import pytest

import list_kinds
import records_pb2 as pb

U, OTHER = "user-1", "user-2"


def today(offset=0):
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


async def code_of(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code(), error.value.details()


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("RECORDS_EXTRA_KINDS_ENABLED", "true")


async def make(records, kind, name=None, user=U, **more):
    return await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=user, name=name or kind.title(), kind=kind, **more))


async def save(records, list_id, amount, unit, category, day=None, user=U, **more):
    request = pb.SaveRecordRequest(
        user_id=user, id=more.pop("id", str(uuid.uuid4())), amount=amount, unit=unit, category=category,
        entry_date=day or today(), list_id=list_id, **more,
    )

    return await records.SaveRecord(request)


# ---------- the pure rules ----------

@pytest.mark.parametrize("kind, amount, unit, category, ok", [
    ("habit", "1", "", "meditate", True), ("habit", "2", "", "meditate", False), ("habit", "1", "x", "meditate", False),
    ("reading", "1", "book", "Dune", True), ("reading", "1", "pages", "Dune", False), ("reading", "5", "book", "Dune", False),
    ("total", "500", "ml", "water", True), ("total", "500", "", "water", False),
    ("average", "7.5", "hours", "sleep", True), ("average", "7.5", " ", "sleep", False),
    ("spending", "450", "rs", "lunch", True), ("workout", "5", "km", "run", True),
])
def test_shape_error_says_whether_a_record_fits_its_kind(kind, amount, unit, category, ok):
    assert (list_kinds.shape_error(kind, amount, unit, category) is None) is ok


def test_the_switch_is_read_when_asked_and_defaults_to_off(monkeypatch):
    monkeypatch.delenv("RECORDS_EXTRA_KINDS_ENABLED", raising=False)
    assert list_kinds.enabled() is False

    for yes in ("true", "TRUE", "1", "yes"):
        monkeypatch.setenv("RECORDS_EXTRA_KINDS_ENABLED", yes)
        assert list_kinds.enabled() is True

    for no in ("", "false", "0", "no", "maybe"):
        monkeypatch.setenv("RECORDS_EXTRA_KINDS_ENABLED", no)
        assert list_kinds.enabled() is False


# ---------- the switch ----------

@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["habit", "total", "average", "reading"])
async def test_a_new_kind_is_refused_while_the_switch_is_off(records, kind, monkeypatch):
    monkeypatch.delenv("RECORDS_EXTRA_KINDS_ENABLED", raising=False)

    code, details = await code_of(make(records, kind))

    assert code == grpc.StatusCode.FAILED_PRECONDITION
    assert "switched off" in details
    assert [item.kind for item in (await records.ListTrackerLists(pb.UserRequest(user_id=U))).lists] == ["spending"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["habit", "total", "average", "reading"])
async def test_a_new_kind_is_made_when_the_switch_is_on(records, on, kind):
    made = await make(records, kind)

    assert made.found and made.list.kind == kind and not made.list.checklist


@pytest.mark.asyncio
async def test_an_unknown_kind_is_still_refused_with_the_switch_on(records, on):
    assert (await code_of(make(records, "diary")))[0] == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_lists_made_before_the_switch_went_off_still_load_and_take_records(records, monkeypatch):
    monkeypatch.setenv("RECORDS_EXTRA_KINDS_ENABLED", "true")
    water = (await make(records, "total", "Water")).list
    monkeypatch.setenv("RECORDS_EXTRA_KINDS_ENABLED", "false")

    assert "total" in [item.kind for item in (await records.ListTrackerLists(pb.UserRequest(user_id=U))).lists]
    assert (await save(records, water.id, "500", "ml", "water")).saved


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["habit", "total", "average", "reading"])
async def test_a_checklist_is_refused_on_every_new_kind(records, on, kind):
    made = await make(records, kind, checklist=True)

    assert made.found and not made.list.checklist  # the flag is dropped, as it is for a workout list


@pytest.mark.asyncio
async def test_a_budget_is_refused_on_a_new_kind(records, on):
    water = (await make(records, "total", "Water")).list

    assert not (await records.SetBudget(pb.SetBudgetRequest(user_id=U, list_id=water.id, amount="100", unit="ml"))).found


# ---------- what each kind accepts ----------

@pytest.mark.asyncio
async def test_a_record_must_fit_its_list_kind(records, on):
    habit = (await make(records, "habit", "Habits")).list
    reading = (await make(records, "reading", "Books")).list
    water = (await make(records, "total", "Water")).list

    assert (await save(records, habit.id, "1", "", "meditate")).saved
    assert (await save(records, reading.id, "1", "book", "Dune")).saved
    assert (await save(records, water.id, "500", "ml", "water")).saved

    for list_id, amount, unit, category in [
        (habit.id, "3", "", "meditate"), (habit.id, "1", "km", "meditate"),
        (reading.id, "1", "", "Dune"), (reading.id, "300", "pages", "Dune"), (water.id, "500", "", "water"),
    ]:
        code, details = await code_of(save(records, list_id, amount, unit, category))

        assert code == grpc.StatusCode.FAILED_PRECONDITION and details  # a reason the page can show


@pytest.mark.asyncio
async def test_workout_details_are_refused_on_a_new_kind(records, on):
    water = (await make(records, "total", "Water")).list

    request = pb.SaveRecordRequest(
        user_id=U, id=str(uuid.uuid4()), amount="500", unit="ml", category="water", entry_date=today(), list_id=water.id,
        has_detail=True, detail=pb.WorkoutDetail(sets=3),
    )

    assert (await code_of(records.SaveRecord(request)))[0] == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_an_edit_that_breaks_the_kind_is_refused(records, on):
    habit = (await make(records, "habit", "Habits")).list
    record_id = str(uuid.uuid4())
    await save(records, habit.id, "1", "", "meditate", id=record_id)

    bad = pb.UpdateRecordRequest(user_id=U, id=record_id, has_amount=True, amount="2")

    assert (await code_of(records.UpdateRecord(bad)))[0] == grpc.StatusCode.FAILED_PRECONDITION
    assert (await records.GetRecord(pb.RecordIdRequest(user_id=U, id=record_id))).record.amount == "1"


@pytest.mark.asyncio
async def test_a_habit_is_done_once_a_day_but_a_retry_with_the_same_id_is_fine(records, on):
    habit = (await make(records, "habit", "Habits")).list
    first = str(uuid.uuid4())

    assert (await save(records, habit.id, "1", "", "meditate", id=first)).saved
    assert not (await save(records, habit.id, "1", "", "meditate", id=first)).saved  # a retry changes nothing
    assert (await code_of(save(records, habit.id, "1", "", "Meditate")))[0] == grpc.StatusCode.ALREADY_EXISTS  # case does not matter
    assert (await save(records, habit.id, "1", "", "read")).saved                      # another habit, same day
    assert (await save(records, habit.id, "1", "", "meditate", day=today(-1))).saved   # same habit, another day
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=U, limit=10, list_id=habit.id))).total == 3


@pytest.mark.asyncio
async def test_a_book_can_be_logged_twice_because_people_reread(records, on):
    books = (await make(records, "reading", "Books")).list

    assert (await save(records, books.id, "1", "book", "Dune")).saved
    assert (await save(records, books.id, "1", "book", "Dune")).saved


@pytest.mark.asyncio
async def test_another_users_list_is_not_found_on_every_path(records, on):
    theirs = (await make(records, "habit", "Habits", user=OTHER)).list

    assert (await code_of(save(records, theirs.id, "1", "", "meditate")))[0] == grpc.StatusCode.NOT_FOUND
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=OTHER, limit=10, list_id=theirs.id))).total == 0


@pytest.mark.asyncio
async def test_moving_a_habit_onto_a_day_it_is_already_done_is_refused(records, on):
    habit = (await make(records, "habit", "Habits")).list
    await save(records, habit.id, "1", "", "meditate", day=today(-1))
    moving = str(uuid.uuid4())
    await save(records, habit.id, "1", "", "meditate", id=moving)

    change = pb.UpdateRecordRequest(user_id=U, id=moving, has_day=True, entry_date=today(-1))

    assert (await code_of(records.UpdateRecord(change)))[0] == grpc.StatusCode.ALREADY_EXISTS
    assert (await records.GetRecord(pb.RecordIdRequest(user_id=U, id=moving))).record.entry_date == today()

    same_day = pb.UpdateRecordRequest(user_id=U, id=moving, has_day=True, entry_date=today())
    assert (await records.UpdateRecord(same_day)).found  # saving a record onto its own day is not a clash
