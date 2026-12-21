"""One user can never read, change or delete another user's records."""

import grpc
import pytest

import records_pb2 as pb

A, B = "user-a", "user-b"
ID = "11111111-1111-4111-8111-111111111111"


async def code_of(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


async def a_has_everything(records):
    await records.SaveJournal(pb.SaveJournalRequest(user_id=A, id="entry-1", title="secret", content="a diary", entry_date="2026-12-01"))
    await records.SaveRecord(pb.SaveRecordRequest(user_id=A, id=ID, amount="450", unit="rs", category="lunch", entry_date="2026-12-01"))
    lists = await records.ListTrackerLists(pb.UserRequest(user_id=A))

    return lists.lists[0].id


@pytest.mark.asyncio
async def test_another_user_cannot_read_a_journal_entry(records):
    await a_has_everything(records)

    assert await code_of(records.GetJournal(pb.JournalIdRequest(user_id=B, id="entry-1"))) == grpc.StatusCode.NOT_FOUND
    assert (await records.ListJournal(pb.ListJournalRequest(user_id=B, limit=5))).total == 0


@pytest.mark.asyncio
async def test_another_user_cannot_overwrite_or_delete_a_journal_entry(records):
    await a_has_everything(records)

    overwrite = pb.SaveJournalRequest(user_id=B, id="entry-1", title="mine", content="mine", entry_date="2026-12-02")
    assert await code_of(records.SaveJournal(overwrite)) == grpc.StatusCode.NOT_FOUND
    assert not (await records.DeleteJournal(pb.JournalIdRequest(user_id=B, id="entry-1"))).deleted

    kept = await records.GetJournal(pb.JournalIdRequest(user_id=A, id="entry-1"))
    assert (kept.title, kept.content) == ("secret", "a diary")


@pytest.mark.asyncio
async def test_another_user_cannot_touch_a_record(records):
    await a_has_everything(records)

    assert not (await records.GetRecord(pb.RecordIdRequest(user_id=B, id=ID))).found
    assert await code_of(records.SetRecordDone(pb.SetRecordDoneRequest(user_id=B, id=ID, done=True))) == grpc.StatusCode.NOT_FOUND
    assert await code_of(records.UpdateRecord(pb.UpdateRecordRequest(user_id=B, id=ID, has_amount=True, amount="1"))) == grpc.StatusCode.NOT_FOUND
    assert not (await records.DeleteRecord(pb.RecordIdRequest(user_id=B, id=ID))).deleted

    overwrite = pb.SaveRecordRequest(user_id=B, id=ID, amount="1", unit="rs", category="x", entry_date="2026-12-01", replace=True)
    assert await code_of(records.SaveRecord(overwrite)) == grpc.StatusCode.NOT_FOUND

    mine = await records.GetRecord(pb.RecordIdRequest(user_id=A, id=ID))
    assert mine.found and mine.record.amount == "450"
    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=B, limit=10))).total == 0


@pytest.mark.asyncio
async def test_another_user_cannot_use_delete_or_budget_another_users_list(records):
    list_id = await a_has_everything(records)

    assert await code_of(records.DeleteTrackerList(pb.TrackerListIdRequest(user_id=B, list_id=list_id))) == grpc.StatusCode.NOT_FOUND
    assert await code_of(records.ClearTrackerList(pb.TrackerListIdRequest(user_id=B, list_id=list_id))) == grpc.StatusCode.NOT_FOUND
    assert not (await records.GetTrackerList(pb.TrackerListIdRequest(user_id=B, list_id=list_id))).found
    assert not (await records.SetBudget(pb.SetBudgetRequest(user_id=B, list_id=list_id, amount="100", unit="rs"))).found
    rename = pb.RenameTrackerListRequest(user_id=B, list_id=list_id, name="mine")
    assert await code_of(records.RenameTrackerList(rename)) == grpc.StatusCode.NOT_FOUND

    # a record saved into someone else's list is refused
    into = pb.SaveRecordRequest(user_id=B, id="22222222-2222-4222-8222-222222222222", amount="5", unit="rs",
                                category="x", entry_date="2026-12-01", list_id=list_id)
    assert await code_of(records.SaveRecord(into)) == grpc.StatusCode.NOT_FOUND

    assert (await records.ListRecords(pb.ListRecordsRequest(user_id=A, limit=10))).total == 1


@pytest.mark.asyncio
async def test_every_call_needs_a_user(records):
    assert await code_of(records.ListJournal(pb.ListJournalRequest(user_id="", limit=5))) == grpc.StatusCode.INVALID_ARGUMENT
    assert await code_of(records.RecordUnits(pb.UserRequest(user_id="  "))) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_dropping_journal_entries_for_messages_never_reaches_another_user(records):
    await records.SaveJournalFromChat(pb.SaveJournalFromChatRequest(
        user_id=A, id="from-chat", title="t", content="c", entry_date="2026-12-01", message_id="m1", conversation_id="c1"))

    assert (await records.DropJournalForMessages(pb.DropJournalForMessagesRequest(user_id=B, message_ids=["m1"]))).dropped == 0
    assert (await records.ListJournal(pb.ListJournalRequest(user_id=A, limit=5))).total == 1
    assert (await records.DropJournalForMessages(pb.DropJournalForMessagesRequest(user_id=A, message_ids=["m1"]))).dropped == 1
