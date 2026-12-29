"""relay_hub: the retriever's side of the records relay, tested against a fake orchestrator."""

import asyncio
import contextvars
import threading

import grpc
import pytest

import relay_hub
import relay_pb2
import relay_pb2_grpc
import chat_pb2
import chat_pb2_grpc


class Orchestrator:
    """Opens Serve like the real one and answers each call with `behave(call)`."""

    def __init__(self, channel, behave, name=None):
        self.calls, self.behave = [], behave
        self.stream = relay_pb2_grpc.RecordsRelayStub(channel).Serve(
            metadata=((relay_hub.INSTANCE_HEADER, name),) if name else None,
        )
        self.task = None

    async def start(self):
        await self.stream.write(relay_pb2.RelayReply())
        self.task = asyncio.get_running_loop().create_task(self._run())
        await asyncio.sleep(0.05)

    async def _run(self):
        while True:
            call = await self.stream.read()
            if call is grpc.aio.EOF:
                return
            self.calls.append(call)
            answer = self.behave(call)
            if answer is not None:
                await self.stream.write(answer)


def echo(call):
    return relay_pb2.RelayReply(call_id=call.call_id, reply=call.request + b"!", code=0)


class Rig:
    def __init__(self):
        self.hub = relay_hub.RelayHub()

    async def __aenter__(self):
        self.server = grpc.aio.server()
        relay_pb2_grpc.add_RecordsRelayServicer_to_server(self.hub, self.server)
        port = self.server.add_insecure_port("127.0.0.1:0")
        await self.server.start()
        self.channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")

        return self

    async def __aexit__(self, *exc):
        await self.channel.close()
        await self.server.stop(None)


def run(coro):
    asyncio.run(coro)


def test_a_thread_gets_the_answer_with_its_ticket_and_method():
    async def go():
        async with Rig() as rig:
            orch = Orchestrator(rig.channel, echo)
            await orch.start()
            reply = await asyncio.to_thread(rig.hub.call_sync, "SaveRecord", b"abc", "tkt")

            assert (reply.code, reply.reply) == (0, b"abc!")
            assert (orch.calls[0].method, orch.calls[0].ticket, orch.calls[0].request) == ("SaveRecord", "tkt", b"abc")

    run(go())


def test_async_callers_work_and_many_at_once_get_their_own_answers():
    async def go():
        async with Rig() as rig:
            await Orchestrator(rig.channel, echo).start()
            replies = await asyncio.gather(*[
                rig.hub.call_async("M", str(i).encode(), "t") for i in range(30)
            ])

            assert [r.reply for r in replies] == [f"{i}!".encode() for i in range(30)]

    run(go())


def test_an_error_code_and_reason_come_back_unchanged():
    async def go():
        async with Rig() as rig:
            await Orchestrator(rig.channel, lambda c: relay_pb2.RelayReply(
                call_id=c.call_id, code=5, details="not found")).start()
            reply = await rig.hub.call_async("M", b"", "t")

            assert (reply.code, reply.details, reply.reply) == (5, "not found", b"")

    run(go())


def test_no_orchestrator_connected_is_unavailable():
    async def go():
        async with Rig() as rig:
            with pytest.raises(relay_hub.RelayUnavailable):
                await rig.hub.call_async("M", b"", "t")

    run(go())


def test_no_ticket_is_unavailable_and_nothing_is_sent(monkeypatch):
    monkeypatch.setattr(relay_hub, "_ticket", lambda: None)  # the suite otherwise pretends a request is open

    async def go():
        async with Rig() as rig:
            orch = Orchestrator(rig.channel, echo)
            await orch.start()
            for ticket in (None, ""):
                with pytest.raises(relay_hub.RelayUnavailable):
                    await rig.hub.call_async("M", b"", ticket)
            await asyncio.sleep(0.05)

            assert orch.calls == []

    run(go())


def test_a_slow_orchestrator_times_out_and_a_late_answer_is_ignored():
    async def go():
        async with Rig() as rig:
            orch = Orchestrator(rig.channel, lambda c: None)
            await orch.start()
            with pytest.raises(relay_hub.RelayTimeout):
                await rig.hub.call_async("M", b"", "t", timeout=0.1)

            conn = next(iter(rig.hub._connections.values()))
            assert conn.pending == {}
            await orch.stream.write(relay_pb2.RelayReply(call_id=orch.calls[0].call_id, reply=b"late"))
            await asyncio.sleep(0.05)  # nothing breaks

            assert (await _second(rig, orch)).reply == b"x"

    async def _second(rig, orch):
        orch.behave = lambda c: relay_pb2.RelayReply(call_id=c.call_id, reply=b"x")

        return await rig.hub.call_async("M", b"", "t")

    run(go())


def test_the_orchestrator_going_away_fails_the_waiting_call_and_later_ones():
    async def go():
        async with Rig() as rig:
            orch = Orchestrator(rig.channel, lambda c: None)
            await orch.start()
            waiting = asyncio.ensure_future(rig.hub.call_async("M", b"", "t", timeout=5))
            await asyncio.sleep(0.05)
            orch.stream.cancel()

            with pytest.raises(relay_hub.RelayUnavailable):
                await waiting
            await asyncio.sleep(0.1)
            with pytest.raises(relay_hub.RelayUnavailable):
                await rig.hub.call_async("M", b"", "t")

    run(go())


def test_a_reconnect_replaces_the_old_stream_and_fails_its_waiting_calls():
    async def go():
        async with Rig() as rig:
            first = Orchestrator(rig.channel, lambda c: None)
            await first.start()
            waiting = asyncio.ensure_future(rig.hub.call_async("M", b"", "t", timeout=5))
            await asyncio.sleep(0.05)

            await Orchestrator(rig.channel, echo).start()

            with pytest.raises(relay_hub.RelayUnavailable):
                await waiting
            assert (await rig.hub.call_async("M", b"q", "t")).reply == b"q!"

    run(go())


def test_each_orchestrator_gets_the_calls_of_its_own_tickets():
    async def go():
        async with Rig() as rig:
            one, two = Orchestrator(rig.channel, echo, "one"), Orchestrator(rig.channel, echo, "two")
            await one.start()
            await two.start()

            for ticket in ("one.a", "two.b", "one.c"):
                assert (await rig.hub.call_async("M", b"q", ticket)).reply == b"q!"

            assert [call.ticket for call in one.calls] == ["one.a", "one.c"]
            assert [call.ticket for call in two.calls] == ["two.b"]

            with pytest.raises(relay_hub.RelayUnavailable):  # never handed to somebody else
                await rig.hub.call_async("M", b"q", "three.d")

    run(go())


def test_one_orchestrator_going_away_or_reconnecting_leaves_the_other_alone():
    async def go():
        async with Rig() as rig:
            slow = []
            one, two = Orchestrator(rig.channel, lambda c: None, "one"), Orchestrator(rig.channel, lambda c: slow.append(c), "two")
            await one.start()
            await two.start()
            waiting = asyncio.ensure_future(rig.hub.call_async("M", b"q", "two.b", timeout=5))
            await asyncio.sleep(0.05)

            one.stream.cancel()
            await asyncio.sleep(0.05)
            with pytest.raises(relay_hub.RelayUnavailable):
                await rig.hub.call_async("M", b"q", "one.a")

            again = Orchestrator(rig.channel, echo, "one")
            await again.start()
            assert (await rig.hub.call_async("M", b"q", "one.a")).reply == b"q!"

            await two.stream.write(echo(slow[0]))
            assert (await waiting).reply == b"q!"

    run(go())


def test_the_hub_does_not_trust_a_first_message_that_is_not_a_hello():
    async def go():
        async with Rig() as rig:
            stream = relay_pb2_grpc.RecordsRelayStub(rig.channel).Serve()
            await stream.write(relay_pb2.RelayReply(call_id=9))
            await asyncio.sleep(0.1)

            assert not rig.hub.connected()

    run(go())


# ---- the ticket interceptor ----

class Servicer(chat_pb2_grpc.HistoryServiceServicer):
    seen = []

    async def ListFacts(self, request, context):
        self.seen.append(("unary", relay_hub.current_ticket.get(),
                          await asyncio.to_thread(relay_hub.current_ticket.get)))
        return chat_pb2.ListFactsResponse()


class ChatS(chat_pb2_grpc.ChatServiceServicer):
    async def Chat(self, request, context):
        Servicer.seen.append(("stream", relay_hub.current_ticket.get(), None))
        yield chat_pb2.ChatEvent(token=chat_pb2.Token(text="x"))


def test_the_interceptor_hands_the_ticket_to_unary_and_stream_handlers_and_clears_it():
    async def go():
        Servicer.seen.clear()
        server = grpc.aio.server(interceptors=[relay_hub.TicketInterceptor()])
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(Servicer(), server)
        chat_pb2_grpc.add_ChatServiceServicer_to_server(ChatS(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            md = (("x-relay-ticket", "abc"),)
            await chat_pb2_grpc.HistoryServiceStub(channel).ListFacts(chat_pb2.ListFactsRequest(user_id="u"), metadata=md)
            [e async for e in chat_pb2_grpc.ChatServiceStub(channel).Chat(chat_pb2.ChatRequest(user_id="u"), metadata=md)]
            await chat_pb2_grpc.HistoryServiceStub(channel).ListFacts(chat_pb2.ListFactsRequest(user_id="u"))

        await server.stop(None)

    run(go())

    assert Servicer.seen[0] == ("unary", "abc", "abc")        # also inside a thread
    assert Servicer.seen[1][:2] == ("stream", "abc")
    assert Servicer.seen[2][1:] == (None, None)               # no header: no ticket, nothing left over
    assert relay_hub.current_ticket.get() is None
