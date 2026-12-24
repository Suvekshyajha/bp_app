"""records_client now goes through the relay: no ticket or relay means nothing is reached."""

import asyncio
import pathlib
import re

import grpc
import pytest

import records_client
import records_pb2
import relay_hub

SERVICE = pathlib.Path(__file__).resolve().parent.parent


def _ping():
    return records_client.call("DefaultTrackerList", records_pb2.UserRequest(user_id="u1"))


def test_a_call_through_the_relay_reaches_the_records_service():
    assert _ping().id


def test_no_ticket_means_nothing_is_reached(monkeypatch):
    monkeypatch.setattr(relay_hub, "_ticket", lambda: None)

    with pytest.raises(records_client.RecordsUnavailable):
        _ping()


def test_no_orchestrator_connected_means_nothing_is_reached(monkeypatch):
    monkeypatch.setattr(relay_hub, "hub", relay_hub.RelayHub())

    with pytest.raises(records_client.RecordsUnavailable):
        _ping()


def test_a_refused_ticket_is_unavailable_not_a_no_such_record(monkeypatch):
    class Refusing:
        def call_sync(self, *a, **k):
            return relay_hub.Reply(grpc.StatusCode.PERMISSION_DENIED.value[0], b"", "ticket")

    monkeypatch.setattr(relay_hub, "hub", Refusing())

    with pytest.raises(records_client.RecordsUnavailable):
        _ping()


def test_a_slow_relay_is_unavailable(monkeypatch):
    class Slow:
        def call_sync(self, *a, **k):
            raise relay_hub.RelayTimeout("x")

    monkeypatch.setattr(relay_hub, "hub", Slow())

    with pytest.raises(records_client.RecordsUnavailable):
        _ping()


def test_the_records_services_no_comes_through_as_a_records_error():
    with pytest.raises(records_client.RecordsError) as error:
        records_client.call("SaveRecord", records_pb2.SaveRecordRequest(
            user_id="u1", id="not-a-uuid", amount="abc", unit="Rs", category="x", entry_date="2026-12-05"))

    assert error.value.code in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT)


def test_a_call_on_the_event_loop_is_refused_instead_of_freezing_it():
    async def on_the_loop():
        return _ping()

    with pytest.raises(RuntimeError, match="to_thread"):
        asyncio.run(on_the_loop())

    assert asyncio.run(asyncio.to_thread(_ping)).id  # the same call from a thread works


def test_the_retriever_has_no_address_token_or_channel_of_its_own_to_records():
    """Records is reached only through the relay: nothing here may name it or open a channel to it."""

    banned = re.compile(r"RECORDS_SERVICE_(ADDRESS|TOKEN)|RECORDS_TLS|records_pb2_grpc|RecordsServiceStub")

    for path in SERVICE.glob("*.py"):
        if path.name.endswith("_pb2.py") or path.name.endswith("_pb2_grpc.py"):
            continue

        assert not banned.search(path.read_text(encoding="utf-8")), path.name
