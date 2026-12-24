"""relay_worker + records_client: the orchestrator answers the retriever's records calls.

A fake retriever serves the relay stream and a fake records service answers; the real worker sits between.
"""

import asyncio

import grpc
import pytest

import records_client
import records_pb2
import records_pb2_grpc
import relay_pb2
import relay_pb2_grpc
import relay_worker
import tickets
from common import resilience

TOKEN = "records-token-for-tests"


class FakeRecords(records_pb2_grpc.RecordsServiceServicer):
    def __init__(self):
        self.seen = []
        self.fail_with = None
        self.delay = 0

    async def SaveRecord(self, request, context):
        self.seen.append((request.user_id, request.category, dict(context.invocation_metadata()).get("authorization")))

        if self.delay:
            await asyncio.sleep(self.delay)

        if self.fail_with:
            await context.abort(*self.fail_with)

        return records_pb2.SaveRecordResponse(saved=True)


class FakeRetriever(relay_pb2_grpc.RecordsRelayServicer):
    """Serves the stream: sends the calls it is given, collects the replies."""

    def __init__(self):
        self.outbox = asyncio.Queue()
        self.replies = {}
        self.connected = 0
        self.auth = []

    async def Serve(self, request_iterator, context):
        self.auth.append(dict(context.invocation_metadata()).get("authorization"))
        hello = await anext(request_iterator)
        assert hello.call_id == 0
        self.connected += 1

        async def read():
            async for reply in request_iterator:
                self.replies[reply.call_id] = reply

        reader = asyncio.get_running_loop().create_task(read())
        try:
            while True:
                call = await self.outbox.get()
                if call is None:
                    return
                yield call
        finally:
            reader.cancel()


async def settle(cond, seconds=3.0):
    deadline = asyncio.get_running_loop().time() + seconds
    while not cond():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.02)


class Rig:
    async def __aenter__(self):
        resilience.reset()
        tickets.reset()
        self.records = FakeRecords()
        self.records_server = grpc.aio.server()
        records_pb2_grpc.add_RecordsServiceServicer_to_server(self.records, self.records_server)
        self.records_port = self.records_server.add_insecure_port("127.0.0.1:0")
        await self.records_server.start()
        records_client.ADDRESS = f"127.0.0.1:{self.records_port}"
        records_client.TOKEN = TOKEN
        await records_client.close()

        self.retriever = FakeRetriever()
        self.retriever_server = grpc.aio.server()
        relay_pb2_grpc.add_RecordsRelayServicer_to_server(self.retriever, self.retriever_server)
        self.retriever_port = self.retriever_server.add_insecure_port("127.0.0.1:0")
        await self.retriever_server.start()
        relay_worker.ADDRESS = f"127.0.0.1:{self.retriever_port}"
        relay_worker.TOKEN = "chat-token"
        relay_worker.TLS_CA = relay_worker.TLS_CLIENT_CERT = relay_worker.TLS_CLIENT_KEY = None
        self.worker = asyncio.get_running_loop().create_task(relay_worker.run())
        await settle(lambda: self.retriever.connected == 1)

        return self

    async def send(self, ticket, method="SaveRecord", **fields):
        call_id = len(self.retriever.replies) + 1000 + self.retriever.outbox.qsize() + len(getattr(self, "_sent", []))
        self._sent = getattr(self, "_sent", []) + [call_id]
        request = records_pb2.SaveRecordRequest(**fields).SerializeToString()
        await self.retriever.outbox.put(relay_pb2.RelayCall(call_id=call_id, ticket=ticket, method=method, request=request))
        await settle(lambda: call_id in self.retriever.replies)

        return self.retriever.replies[call_id]

    async def __aexit__(self, *exc):
        self.worker.cancel()
        await asyncio.gather(self.worker, return_exceptions=True)
        await records_client.close()
        await self.retriever_server.stop(None)
        await self.records_server.stop(None)


def run(coro):
    asyncio.run(coro)


def test_a_valid_ticket_reaches_records_as_the_tickets_user_with_the_token():
    async def go():
        async with Rig() as rig:
            reply = await rig.send(tickets.issue("real-user"), id="r1", category="lunch")

            assert reply.code == 0
            assert records_pb2.SaveRecordResponse.FromString(reply.reply).saved
            assert rig.records.seen == [("real-user", "lunch", f"Bearer {TOKEN}")]
            assert rig.retriever.auth == ["Bearer chat-token"]

    run(go())


def test_the_user_the_retriever_writes_in_the_request_is_overwritten():
    async def go():
        async with Rig() as rig:
            await rig.send(tickets.issue("real-user"), user_id="someone-else", id="r1", category="x")

            assert rig.records.seen[0][0] == "real-user"

    run(go())


@pytest.mark.parametrize("ticket", ["", "forged", "x" * 43])
def test_an_unknown_ticket_is_refused_and_records_is_never_called(ticket):
    async def go():
        async with Rig() as rig:
            reply = await rig.send(ticket, id="r1", category="x")

            assert (reply.code, reply.details) == (relay_worker.PERMISSION_DENIED, "ticket")
            assert rig.records.seen == []

    run(go())


def test_a_closed_ticket_works_in_its_grace_and_not_after(monkeypatch):
    async def go():
        async with Rig() as rig:
            ticket = tickets.issue("u")
            tickets.close(ticket)
            assert (await rig.send(ticket, id="a", category="x")).code == 0

            later = tickets._now() + tickets.GRACE_SECONDS + 1
            monkeypatch.setattr(tickets, "_now", lambda: later)
            assert (await rig.send(ticket, id="b", category="x")).code == relay_worker.PERMISSION_DENIED
            assert len(rig.records.seen) == 1

    run(go())


def test_what_records_says_no_to_is_passed_through_with_its_code_and_reason():
    async def go():
        async with Rig() as rig:
            rig.records.fail_with = (grpc.StatusCode.NOT_FOUND, "no such list")
            reply = await rig.send(tickets.issue("u"), id="r", category="x")

            assert (reply.code, reply.details, reply.reply) == (grpc.StatusCode.NOT_FOUND.value[0], "no such list", b"")

    run(go())


def test_records_being_down_is_unavailable_and_the_stream_goes_on():
    async def go():
        async with Rig() as rig:
            await rig.records_server.stop(None)
            reply = await rig.send(tickets.issue("u"), id="r", category="x")

            assert (reply.code, reply.details) == (grpc.StatusCode.UNAVAILABLE.value[0], "unreachable")
            assert not rig.worker.done()

    run(go())


def test_a_slow_records_service_is_a_timeout(monkeypatch):
    async def go():
        monkeypatch.setattr(records_client, "TIMEOUT_SECONDS", 0.2)
        async with Rig() as rig:
            rig.records.delay = 1
            reply = await rig.send(tickets.issue("u"), id="r", category="x")

            assert (reply.code, reply.details) == (grpc.StatusCode.DEADLINE_EXCEEDED.value[0], "timeout")

    run(go())


def test_an_unknown_method_or_bad_bytes_is_refused_without_calling_records():
    async def go():
        async with Rig() as rig:
            ticket = tickets.issue("u")
            unknown = await rig.send(ticket, method="DropEverything", id="r")
            await rig.retriever.outbox.put(relay_pb2.RelayCall(call_id=7, ticket=ticket, method="SaveRecord", request=b"\xff\xff\xff"))
            await settle(lambda: 7 in rig.retriever.replies)

            invalid = grpc.StatusCode.INVALID_ARGUMENT.value[0]
            assert unknown.code == invalid and rig.retriever.replies[7].code == invalid
            assert rig.records.seen == []

    run(go())


def test_many_calls_at_once_each_get_their_own_answer():
    async def go():
        async with Rig() as rig:
            rig.records.delay = 0.05
            ticket = tickets.issue("u")
            replies = await asyncio.gather(*[rig.send(ticket, id=f"r{i}", category=f"c{i}") for i in range(20)])

            assert all(records_pb2.SaveRecordResponse.FromString(r.reply).saved for r in replies)
            assert sorted(seen[1] for seen in rig.records.seen) == sorted(f"c{i}" for i in range(20))

    run(go())


def test_the_worker_reconnects_when_the_stream_drops(monkeypatch):
    async def go():
        monkeypatch.setattr(resilience, "backoff", lambda *a, **k: 0.05)
        async with Rig() as rig:
            await rig.retriever.outbox.put(None)  # the retriever ends the stream
            await settle(lambda: rig.retriever.connected == 2)

            assert (await rig.send(tickets.issue("u"), id="r", category="x")).code == 0

    run(go())
