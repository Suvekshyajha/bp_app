"""Every call of the contract, over a real gRPC connection."""

import uuid
from datetime import date, datetime, timedelta, timezone

import grpc
import pytest

import records_pb2 as pb

U = "user-1"


async def code_of(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


def new_id():
    return str(uuid.uuid4())


def today():
    return datetime.now(timezone.utc).date().isoformat()


async def save_record(records, amount="450", unit="rs", category="lunch", day=None, **more):
    record_id = more.pop("id", new_id())
    request = pb.SaveRecordRequest(
        user_id=U, id=record_id, amount=amount, unit=unit, category=category, entry_date=day or today(), **more,
    )
    await records.SaveRecord(request)

    return record_id


# ---------------- journal ----------------

@pytest.mark.asyncio
async def test_a_journal_entry_is_saved_read_listed_and_deleted(records):
    saved = await records.SaveJournal(pb.SaveJournalRequest(
        user_id=U, id="e1", title="Hike", content="Went up the hill.", entry_date="2026-12-01", mood=4, tags=["#Fun", "fun", "Hills"],
    ))

    assert (saved.title, saved.mood, list(saved.tags)) == ("Hike", 4, ["fun", "hills"])

    got = await records.GetJournal(pb.JournalIdRequest(user_id=U, id="e1"))
    assert got.content == "Went up the hill." and got.entry_date == "2026-12-01"

    listed = await records.ListJournal(pb.ListJournalRequest(user_id=U, query="hill", limit=5))
    assert (listed.total, listed.matched, [e.id for e in listed.entries]) == (1, 1, ["e1"])
    assert listed.entries[0].has_content and listed.entries[0].preview == "Went up the hill."

    assert (await records.DeleteJournal(pb.JournalIdRequest(user_id=U, id="e1"))).deleted
    assert await code_of(records.GetJournal(pb.JournalIdRequest(user_id=U, id="e1"))) == grpc.StatusCode.NOT_FOUND


@pytest.mark.asyncio
@pytest.mark.parametrize("fields", [
    {"title": "", "content": "", "entry_date": "2026-12-01"},            # empty
    {"title": "t", "content": "c", "entry_date": "not a day"},          # no real day
    {"title": "t", "content": "c", "entry_date": "1960-01-01"},          # before 1970
    {"title": "t", "content": "c", "entry_date": "2026-12-01", "mood": 9},
    {"title": "t", "content": "x" * 10_001, "entry_date": "2026-12-01"},
])
async def test_an_invalid_journal_entry_is_refused(records, fields):
    code = await code_of(records.SaveJournal(pb.SaveJournalRequest(user_id=U, id="e1", **fields)))

    assert code == grpc.StatusCode.INVALID_ARGUMENT
    assert (await records.ListJournal(pb.ListJournalRequest(user_id=U, limit=5))).total == 0


@pytest.mark.asyncio
async def test_a_journal_id_must_be_plain(records):
    for bad in ("", "has space", "x" * 65, "semi;colon"):
        request = pb.SaveJournalRequest(user_id=U, id=bad, title="t", content="c", entry_date="2026-12-01")

        assert await code_of(records.SaveJournal(request)) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_a_chat_entry_is_saved_once_and_dropped_with_its_message_unless_edited(records):
    first = pb.SaveJournalFromChatRequest(
        user_id=U, id="c1", title="t", content="from chat", entry_date="2026-12-01", message_id="m1", conversation_id="chat-1")
    assert (await records.SaveJournalFromChat(first)).saved
    assert not (await records.SaveJournalFromChat(first)).saved       # the same approval twice

    second = pb.SaveJournalFromChatRequest(
        user_id=U, id="c2", title="t", content="another", entry_date="2026-12-02", message_id="m2", conversation_id="chat-1")
    await records.SaveJournalFromChat(second)
    # the user edits the second one on the page: it is theirs now
    await records.SaveJournal(pb.SaveJournalRequest(user_id=U, id="c2", title="t", content="edited", entry_date="2026-12-02"))

    dropped = await records.DropJournalForMessages(pb.DropJournalForMessagesRequest(user_id=U, message_ids=["m1", "m2"]))

    assert dropped.dropped == 1
    assert [e.id for e in (await records.ListJournal(pb.ListJournalRequest(user_id=U, limit=5))).entries] == ["c2"]


@pytest.mark.asyncio
async def test_days_ids_and_change_candidates(records):
    for entry_id, day, chat in (("a", "2026-12-01", "chat-1"), ("b", "2026-12-02", "chat-2")):
        await records.SaveJournalFromChat(pb.SaveJournalFromChatRequest(
            user_id=U, id=entry_id, title=entry_id, content=f"text {entry_id}", entry_date=day, message_id="m" + entry_id,
            conversation_id=chat))

    days = await records.JournalDays(pb.JournalRangeRequest(user_id=U, date_from="2026-12-01", date_to="2026-12-31"))
    assert [(d.entry_date, d.count) for d in days.days] == [("2026-12-01", 1), ("2026-12-02", 1)]

    with_entries = await records.JournalEntryDays(pb.JournalRangeRequest(user_id=U, date_from="2026-12-01", date_to="2026-12-31"))
    assert list(with_entries.days) == ["2026-12-02", "2026-12-01"]

    between = await records.JournalIdsBetween(pb.JournalRangeRequest(user_id=U, date_from="2026-12-02", date_to="2026-12-02"))
    assert [i.id for i in between.items] == ["b"]

    found = await records.JournalChangeCandidates(pb.JournalChangeCandidatesRequest(user_id=U, conversation_id="chat-1"))
    assert [(c.id, c.from_this_chat) for c in found.candidates] == [("a", True), ("b", False)]
    assert found.candidates[0].content == "text a"

    one_day = await records.JournalChangeCandidates(
        pb.JournalChangeCandidatesRequest(user_id=U, conversation_id="chat-1", day="2026-12-02"))
    assert [c.id for c in one_day.candidates] == ["b"]


@pytest.mark.asyncio
async def test_vectors_are_stored_only_if_the_entry_did_not_change_meanwhile(records):
    await records.SaveJournal(pb.SaveJournalRequest(user_id=U, id="e1", title="t", content="c", entry_date="2026-12-01"))

    waiting = await records.JournalWithoutVector(pb.JournalWithoutVectorRequest(user_id=U, limit=10))
    assert [e.id for e in waiting.entries] == ["e1"] and waiting.entries[0].text == "t\nc"
    version = waiting.entries[0].updated_at

    assert (await records.SetJournalVector(pb.SetJournalVectorRequest(user_id=U, id="e1", vector="[0.1,0.2]", updated_at=version))).stored

    read = await records.ReadJournalVectors(pb.ReadJournalVectorsRequest(user_id=U, ids=["e1"]))
    assert [(v.id, v.vector) for v in read.vectors] == [("e1", "[0.1,0.2]")]
    versions = await records.JournalVectorVersions(pb.JournalVectorVersionsRequest(user_id=U))
    assert [v.id for v in versions.versions] == ["e1"]

    # the entry changes: the vector is dropped, and an older version is refused
    await records.SaveJournal(pb.SaveJournalRequest(user_id=U, id="e1", title="t", content="changed", entry_date="2026-12-01"))
    assert not (await records.SetJournalVector(pb.SetJournalVectorRequest(user_id=U, id="e1", vector="[9]", updated_at=version))).stored
    assert not (await records.ReadJournalVectors(pb.ReadJournalVectorsRequest(user_id=U, ids=["e1"]))).vectors


# ---------------- tracker records ----------------

@pytest.mark.asyncio
async def test_a_record_is_saved_listed_totalled_and_deleted(records):
    first = await save_record(records, "100", "rs", "coffee")
    await save_record(records, "50.5", "rs", "coffee")
    await save_record(records, "20", "km", "run")

    listed = await records.ListRecords(pb.ListRecordsRequest(user_id=U, limit=10))
    assert (listed.total, listed.matched) == (3, 3)

    totals = await records.RecordTotals(pb.RecordTotalsRequest(user_id=U, date_from="2026-01-01", date_to="2099-01-01"))
    assert [(t.category, t.unit, t.total, t.count) for t in totals.totals] == [("coffee", "rs", "150.5", 2), ("run", "km", "20", 1)]

    assert list((await records.RecordUnits(pb.UserRequest(user_id=U))).values) == ["km", "rs"]
    assert list((await records.RecordCategories(pb.UserRequest(user_id=U))).values) == ["coffee", "run"]

    assert (await records.DeleteRecord(pb.RecordIdRequest(user_id=U, id=first))).deleted
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=U, limit=10))).total == 2


@pytest.mark.asyncio
async def test_saving_the_same_id_twice_makes_one_record_and_a_page_edit_changes_it(records):
    record_id = new_id()
    request = pb.SaveRecordRequest(user_id=U, id=record_id, amount="450", unit="rs", category="Lunch", entry_date=today())

    assert (await records.SaveRecord(request)).saved
    assert not (await records.SaveRecord(request)).saved
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=U, limit=10))).total == 1

    request.amount, request.replace = "500", True
    assert (await records.SaveRecord(request)).saved

    got = (await records.GetRecord(pb.RecordIdRequest(user_id=U, id=record_id))).record
    assert (got.amount, got.category) == ("500", "lunch")      # saved in lower case


@pytest.mark.asyncio
@pytest.mark.parametrize("fields", [
    {"amount": "0"}, {"amount": "-5"}, {"amount": "abc"}, {"amount": "NaN"}, {"amount": "1e9999"},
    {"amount": "1000000001"}, {"amount": "1.123456"},
    {"category": ""}, {"category": "x" * 41}, {"unit": "x" * 21},
    {"entry_date": "2999-01-01"}, {"entry_date": "yesterday"}, {"entry_date": "1960-01-01"},
])
async def test_an_invalid_record_is_refused_and_nothing_is_saved(records, fields):
    base = {"amount": "450", "unit": "rs", "category": "lunch", "entry_date": today()}
    request = pb.SaveRecordRequest(user_id=U, id=new_id(), **{**base, **fields})

    assert await code_of(records.SaveRecord(request)) == grpc.StatusCode.INVALID_ARGUMENT
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=U, limit=10))).total == 0


@pytest.mark.asyncio
async def test_a_record_id_must_be_plain(records):
    for bad in ("", "a b", "y" * 65):
        request = pb.SaveRecordRequest(user_id=U, id=bad, amount="5", unit="", category="x", entry_date=today())

        assert await code_of(records.SaveRecord(request)) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_a_checklist_item_may_have_no_price_yet_but_a_plain_list_may_not(records):
    checklist = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Groceries", kind="spending", checklist=True))).list
    plain = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Bills", kind="spending"))).list

    assert await save_record(records, "0", "", "milk", list_id=checklist.id)
    request = pb.SaveRecordRequest(user_id=U, id=new_id(), amount="0", category="rent", entry_date=today(), list_id=plain.id)
    assert await code_of(records.SaveRecord(request)) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_workout_details_belong_to_workout_lists_and_are_checked(records):
    gym = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Gym", kind="workout"))).list
    detail = pb.WorkoutDetail(sets=3, reps=10, weight="40", weight_unit="kg", minutes=25)

    record_id = await save_record(records, "0", "", "bench press", list_id=gym.id, detail=detail, has_detail=True)
    got = (await records.GetRecord(pb.RecordIdRequest(user_id=U, id=record_id))).record
    assert (got.detail.sets, got.detail.reps, got.detail.weight, got.detail.weight_unit, got.detail.minutes) == (3, 10, "40", "kg", 25)

    wrong_list = pb.SaveRecordRequest(user_id=U, id=new_id(), amount="5", category="x", entry_date=today(), detail=detail, has_detail=True)
    assert await code_of(records.SaveRecord(wrong_list)) == grpc.StatusCode.INVALID_ARGUMENT

    too_many_sets = pb.SaveRecordRequest(
        user_id=U, id=new_id(), amount="0", category="x", entry_date=today(), list_id=gym.id,
        detail=pb.WorkoutDetail(sets=5000), has_detail=True)
    assert await code_of(records.SaveRecord(too_many_sets)) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_update_changes_only_the_fields_given(records):
    record_id = await save_record(records, "450", "rs", "lunch")

    changed = await records.UpdateRecord(pb.UpdateRecordRequest(user_id=U, id=record_id, has_amount=True, amount="500"))
    assert (changed.record.amount, changed.record.unit, changed.record.category) == ("500", "rs", "lunch")

    bad = pb.UpdateRecordRequest(user_id=U, id=record_id, has_amount=True, amount="-1")
    assert await code_of(records.UpdateRecord(bad)) == grpc.StatusCode.INVALID_ARGUMENT
    assert (await records.GetRecord(pb.RecordIdRequest(user_id=U, id=record_id))).record.amount == "500"


@pytest.mark.asyncio
async def test_ticking_a_record_and_finding_the_latest_and_a_repeat(records):
    record_id = await save_record(records, "60", "rs", "milk", message_id="m1", conversation_id="chat-1")

    done = await records.SetRecordDone(pb.SetRecordDoneRequest(user_id=U, id=record_id, done=True))
    assert done.record.done

    latest = await records.LatestRecordInChat(pb.LatestRecordInChatRequest(user_id=U, conversation_id="chat-1"))
    assert latest.found and latest.record.id == record_id
    assert not (await records.LatestRecordInChat(pb.LatestRecordInChatRequest(user_id=U, conversation_id="other"))).found

    repeat = pb.FindRepeatRecordRequest(user_id=U, conversation_id="chat-1", amount="60", unit="rs", category="milk", entry_date=today())
    assert (await records.FindRepeatRecord(repeat)).found
    repeat.amount = "61"
    assert not (await records.FindRepeatRecord(repeat)).found


# ---------------- lists, budgets, rates ----------------

@pytest.mark.asyncio
async def test_the_default_list_is_made_when_needed_and_lists_are_checked(records):
    existing = await records.ExistingTrackerLists(pb.UserRequest(user_id=U))
    assert not existing.lists                                     # reading never makes the default list

    all_lists = await records.ListTrackerLists(pb.UserRequest(user_id=U))
    assert [(l.name, l.is_default) for l in all_lists.lists] == [("Expenses", True)]

    created = await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="  #Groceries ", kind="spending", checklist=True))
    assert created.found and created.list.name == "Groceries" and created.list.checklist

    taken = pb.CreateTrackerListRequest(user_id=U, name="groceries", kind="spending")
    assert await code_of(records.CreateTrackerList(taken)) == grpc.StatusCode.ALREADY_EXISTS
    bad_kind = pb.CreateTrackerListRequest(user_id=U, name="x", kind="nonsense")
    assert await code_of(records.CreateTrackerList(bad_kind)) == grpc.StatusCode.INVALID_ARGUMENT
    too_long = pb.CreateTrackerListRequest(user_id=U, name="y" * 41, kind="spending")
    assert await code_of(records.CreateTrackerList(too_long)) == grpc.StatusCode.INVALID_ARGUMENT

    renamed = await records.RenameTrackerList(pb.RenameTrackerListRequest(user_id=U, list_id=created.list.id, name="Shopping"))
    assert renamed.list.name == "Shopping"


@pytest.mark.asyncio
async def test_deleting_and_clearing_a_list(records):
    groceries = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Groceries", kind="spending"))).list
    await save_record(records, "10", "rs", "tea", list_id=groceries.id)
    await save_record(records, "20", "rs", "tea", list_id=groceries.id)

    assert (await records.ClearTrackerList(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).deleted
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=U, limit=10, list_id=groceries.id))).total == 0
    assert (await records.GetTrackerList(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).found

    assert (await records.DeleteTrackerList(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).deleted
    assert not (await records.GetTrackerList(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).found


@pytest.mark.asyncio
async def test_a_budget_is_set_worked_out_from_the_records_and_cleared(records):
    groceries = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Groceries", kind="spending"))).list
    assert not (await records.GetBudgetStatus(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).found   # no budget yet

    assert (await records.SetBudget(pb.SetBudgetRequest(user_id=U, list_id=groceries.id, amount="1000", unit="Rs"))).found
    assert not (await records.SetBudget(pb.SetBudgetRequest(user_id=U, list_id=groceries.id, amount="-5", unit="Rs"))).found
    assert not (await records.SetBudget(pb.SetBudgetRequest(user_id=U, list_id=groceries.id, amount="abc", unit="Rs"))).found

    await save_record(records, "300", "rs", "rice", list_id=groceries.id)
    status = (await records.GetBudgetStatus(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).status
    assert (status.budget, status.spent, status.remaining, status.over) == ("1000", "300", "700", False)
    assert status.sentence == "Groceries: 700 Rs left of 1,000 Rs."

    await save_record(records, "800", "rs", "oil", list_id=groceries.id)
    status = (await records.GetBudgetStatus(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).status
    assert status.over and status.sentence.startswith("Groceries is over budget by 100")

    assert (await records.ClearBudget(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).deleted
    assert not (await records.GetBudgetStatus(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).found


@pytest.mark.asyncio
async def test_a_rate_converts_other_units_in_the_budget(records):
    groceries = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Trip", kind="spending"))).list
    await records.SetBudget(pb.SetBudgetRequest(user_id=U, list_id=groceries.id, amount="1000", unit="Rs"))
    await save_record(records, "100", "inr", "taxi", list_id=groceries.id)

    status = (await records.GetBudgetStatus(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).status
    assert status.spent == "0" and list(status.missing) == ["inr"]        # no rate yet: left out, and asked for

    assert (await records.SetRate(pb.SetRateRequest(user_id=U, amount_a="1", unit_a="INR", amount_b="1.6", unit_b="Rs"))).saved
    assert not (await records.SetRate(pb.SetRateRequest(user_id=U, amount_a="0", unit_a="INR", amount_b="1.6", unit_b="Rs"))).saved
    assert not (await records.SetRate(pb.SetRateRequest(user_id=U, amount_a="x", unit_a="INR", amount_b="1.6", unit_b="Rs"))).saved

    rates = (await records.ListRates(pb.UserRequest(user_id=U))).rates
    assert {(r.from_unit, r.to_unit) for r in rates} == {("inr", "rs"), ("rs", "inr")}

    status = (await records.GetBudgetStatus(pb.TrackerListIdRequest(user_id=U, list_id=groceries.id))).status
    assert status.spent == "160" and list(status.converted) == ["inr"]
    assert set((await records.UnitsInUse(pb.UserRequest(user_id=U))).values) == {"rs", "inr"}


@pytest.mark.asyncio
async def test_the_service_never_logs_what_the_user_wrote(records, caplog):
    caplog.set_level("DEBUG")
    await records.SaveJournal(pb.SaveJournalRequest(user_id=U, id="e1", title="TOPSECRETTITLE", content="TOPSECRETTEXT", entry_date="2026-12-01"))
    refused = pb.SaveJournalRequest(user_id=U, id="e2", title="TOPSECRETTITLE", content="TOPSECRETTEXT", entry_date="not a day")
    assert await code_of(records.SaveJournal(refused)) == grpc.StatusCode.INVALID_ARGUMENT
    await save_record(records, "123456", "rs", "secretcategory")

    assert "TOPSECRET" not in caplog.text and "secretcategory" not in caplog.text and "123456" not in caplog.text


@pytest.mark.asyncio
async def test_the_list_cap_and_a_foreign_list_have_their_own_answers(records, monkeypatch):
    import tracker_lists

    monkeypatch.setattr(tracker_lists, "MAX_LISTS_PER_USER", 3)   # the default list counts
    await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="One", kind="spending"))
    await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="Two", kind="spending"))

    full = pb.CreateTrackerListRequest(user_id=U, name="Three", kind="spending")
    assert await code_of(records.CreateTrackerList(full)) == grpc.StatusCode.RESOURCE_EXHAUSTED

    mine = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id="user-2", name="Mine", kind="spending"))).list
    assert await code_of(records.RenameTrackerList(pb.RenameTrackerListRequest(user_id=U, list_id=mine.id, name="Stolen"))) \
        == grpc.StatusCode.NOT_FOUND
    assert await code_of(records.DeleteTrackerList(pb.TrackerListIdRequest(user_id=U, list_id=mine.id))) == grpc.StatusCode.NOT_FOUND
    assert await code_of(records.ClearTrackerList(pb.TrackerListIdRequest(user_id=U, list_id=mine.id))) == grpc.StatusCode.NOT_FOUND

    one = (await records.ListTrackerLists(pb.UserRequest(user_id=U))).lists[1]
    clash = pb.RenameTrackerListRequest(user_id=U, list_id=one.id, name="two")
    assert await code_of(records.RenameTrackerList(clash)) == grpc.StatusCode.ALREADY_EXISTS


@pytest.mark.asyncio
async def test_the_cap_on_records_answers_resource_exhausted_for_a_page_edit_too(records, monkeypatch):
    import tracker_repo

    monkeypatch.setattr(tracker_repo, "MAX_RECORDS_PER_USER", 1)
    await save_record(records, "1")

    assert not (await records.SaveRecord(pb.SaveRecordRequest(
        user_id=U, id=new_id(), amount="2", category="x", entry_date=today(),
    ))).saved


@pytest.mark.asyncio
async def test_what_the_user_wrote_is_encrypted_at_rest(records):
    import sqlite3

    from database import engine

    gym = (await records.CreateTrackerList(pb.CreateTrackerListRequest(user_id=U, name="SECRETGYM", kind="workout"))).list
    await records.SaveJournal(pb.SaveJournalRequest(
        user_id=U, id="e1", title="SECRETTITLE", content="SECRETBODY", entry_date="2026-12-01", mood=4, tags=["secrettag"]))
    version = (await records.JournalWithoutVector(pb.JournalWithoutVectorRequest(user_id=U, limit=5))).entries[0].updated_at
    await records.SetJournalVector(pb.SetJournalVectorRequest(user_id=U, id="e1", vector="[0.123456]", updated_at=version))
    await save_record(
        records, "0", "SECRETUNIT", "secretcat", list_id=gym.id, has_detail=True, detail=pb.WorkoutDetail(sets=777, weight="88.5", weight_unit="kg"))
    await records.SetBudget(pb.SetBudgetRequest(user_id=U, list_id=(await records.DefaultTrackerList(pb.UserRequest(user_id=U))).id,
                                                amount="123456", unit="SECRETBUD"))

    path = engine.url.database
    with sqlite3.connect(path) as connection:
        dump = "\n".join(
            str(row) for table in ("journal_entries", "tracker_lists", "tracker_records", "unit_rates")
            for row in connection.execute(f"SELECT * FROM {table}")
        )

    for secret in ("SECRET", "secret", "0.123456", "88.5", "123456"):
        assert secret not in dump
