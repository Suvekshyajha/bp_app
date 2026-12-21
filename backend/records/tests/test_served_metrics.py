"""The records service counts the calls it receives (shown on its metrics page as "records (served)")."""

import grpc
import pytest

import records_pb2
from common import resilience

NAME = "records (served)"


@pytest.fixture(autouse=True)
def clean():
    resilience.reset()
    yield
    resilience.reset()


def ops():
    return resilience.snapshot()["providers"][NAME]["ops"]


@pytest.mark.asyncio
async def test_a_good_call_and_a_refused_one_are_both_counted(records):
    await records.DefaultTrackerList(records_pb2.UserRequest(user_id="u1"))

    with pytest.raises(grpc.aio.AioRpcError):
        await records.DefaultTrackerList(records_pb2.UserRequest(user_id="u1"), token="wrong-token")

    assert ops()["DefaultTrackerList"]["calls"] == 2
    assert ops()["DefaultTrackerList"]["outcomes"] == {"ok": 1, "client": 1}  # the wrong token is "rejected"


@pytest.mark.asyncio
async def test_a_call_the_service_refuses_is_counted_as_rejected(records):
    with pytest.raises(grpc.aio.AioRpcError):
        await records.SaveRecord(records_pb2.SaveRecordRequest(
            user_id="u1", id="r1", amount="-5", unit="Rs", category="lunch", entry_date="2026-12-05",
        ))

    assert ops()["SaveRecord"]["outcomes"] == {"client": 1}


@pytest.mark.asyncio
async def test_the_numbers_hold_no_user_text(records):
    await records.SaveRecord(records_pb2.SaveRecordRequest(
        user_id="user-xyz-secret", id="r1", amount="450", unit="Rs", category="lunch-secret",
        entry_date="2026-12-05",
    ))

    shown = str(resilience.snapshot())

    assert "SaveRecord" in shown
    for secret in ("user-xyz-secret", "lunch-secret", "450"):
        assert secret not in shown


def test_the_service_limits_nothing_because_it_is_only_called():
    resilience.served(NAME)

    assert resilience.snapshot()["providers"][NAME]["limit"] == 0
