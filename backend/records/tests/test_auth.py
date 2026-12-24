"""Nobody without the token reaches any data."""

import grpc
import pytest

import records_pb2


async def status_of(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


@pytest.mark.asyncio
async def test_a_call_without_the_token_is_refused(stub):
    client, _ = stub

    assert await status_of(client.RecordUnits(records_pb2.UserRequest(user_id="a"))) == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_a_study_call_without_the_token_is_refused(stub):
    client, _ = stub

    assert await status_of(client.StudyCounts(records_pb2.StudyCountsRequest(user_id="a", today="2026-12-24"))) == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_a_call_with_a_wrong_token_is_refused_and_changes_nothing(stub, records):
    client, _ = stub
    request = records_pb2.SaveJournalRequest(user_id="a", id="e1", title="t", content="c", entry_date="2026-12-01")

    wrong = client.SaveJournal(request, metadata=(("authorization", "Bearer not-the-token"),))
    assert await status_of(wrong) == grpc.StatusCode.UNAUTHENTICATED

    listed = await records.ListJournal(records_pb2.ListJournalRequest(user_id="a", limit=5))
    assert listed.total == 0


@pytest.mark.asyncio
async def test_the_right_token_works(records):
    assert (await records.Health(records_pb2.HealthRequest())).ok
