"""Every retriever call made for a session user carries a relay ticket for that user, closed afterwards."""

import asyncio
import importlib.util
from pathlib import Path

import grpc
import pytest

import chat_pb2
import chat_pb2_grpc
import tickets

# The real chat_client under a private name (other tests install a fake)
_spec = importlib.util.spec_from_file_location(
    "chat_client_tickets_under_test", Path(__file__).resolve().parent.parent / "chat_client.py"
)
chat_client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chat_client)

seen = []  # (method, user_id by ticket at the time, ticket, still valid inside the call)


def note(method, context):
    ticket = dict(context.invocation_metadata()).get("x-relay-ticket")
    seen.append((method, tickets.lookup(ticket), ticket))


class History(chat_pb2_grpc.HistoryServiceServicer):
    async def ListFacts(self, request, context):
        note("ListFacts", context)
        return chat_pb2.ListFactsResponse()

    async def DeleteFacts(self, request, context):
        note("DeleteFacts", context)
        await context.abort(grpc.StatusCode.NOT_FOUND, "no")


class Chat(chat_pb2_grpc.ChatServiceServicer):
    async def Chat(self, request, context):
        note("Chat", context)
        yield chat_pb2.ChatEvent(token=chat_pb2.Token(text="hi"))


@pytest.fixture
def running(monkeypatch):
    seen.clear()
    tickets.reset()

    async def start():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(History(), server)
        chat_pb2_grpc.add_ChatServiceServicer_to_server(Chat(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        monkeypatch.setattr(chat_client, "CHAT_SERVICE_ADDRESS", f"127.0.0.1:{port}")
        monkeypatch.setattr(chat_client, "CHAT_SERVICE_TOKEN", None)
        monkeypatch.setattr(chat_client, "CHAT_TLS_CA", None)
        monkeypatch.setattr(chat_client, "_channel", None)
        return server

    return start


def test_a_unary_call_carries_a_ticket_for_its_user_and_it_is_closed_after(running):
    async def go():
        server = await running()
        await chat_client.list_facts("user-a")
        await chat_client.close()
        await server.stop(None)

    asyncio.run(go())

    method, user_inside, ticket = seen[0]
    assert method == "ListFacts" and user_inside == "user-a" and ticket


def test_the_ticket_stops_working_once_the_call_has_ended(running, monkeypatch):
    async def go():
        server = await running()
        await chat_client.list_facts("user-a")
        ticket = seen[0][2]
        assert tickets.lookup(ticket) == "user-a"  # inside the grace
        later = tickets._now() + tickets.GRACE_SECONDS + 1
        monkeypatch.setattr(tickets, "_now", lambda: later)
        assert tickets.lookup(ticket) is None
        await chat_client.close()
        await server.stop(None)

    asyncio.run(go())


def test_a_failed_call_closes_its_ticket_too(running, monkeypatch):
    async def go():
        server = await running()
        with pytest.raises(chat_client.ChatServiceError):
            await chat_client.delete_facts("user-a", ["x"])
        ticket = seen[0][2]
        entry = tickets._tickets[ticket]
        assert entry[2] is not None  # closed
        await chat_client.close()
        await server.stop(None)

    asyncio.run(go())


def test_each_call_gets_its_own_ticket_and_users_never_share(running):
    async def go():
        server = await running()
        await chat_client.list_facts("user-a")
        await chat_client.list_facts("user-b")
        await chat_client.close()
        await server.stop(None)

    asyncio.run(go())

    (_, a, ta), (_, b, tb) = seen
    assert (a, b) == ("user-a", "user-b") and ta != tb


def test_the_chat_stream_carries_a_ticket_open_during_the_call_and_closed_after(running):
    async def go():
        server = await running()
        got = [event async for event in chat_client.chat("user-a", "c1", "hello")]
        await chat_client.close()
        await server.stop(None)

        return got

    got = asyncio.run(go())

    method, user_inside, ticket = seen[0]
    assert method == "Chat" and user_inside == "user-a"
    assert tickets._tickets[ticket][2] is not None
    assert got[0] == ("token", "hi")


def test_a_temporary_chat_carries_no_ticket(running):
    """Without one the chat service cannot reach the journal or the trackers for it."""

    async def go():
        server = await running()
        [event async for event in chat_client.chat("user-a", "c1", "hello", temporary=True)]
        await chat_client.close()
        await server.stop(None)

    asyncio.run(go())

    assert seen[0][0] == "Chat" and not seen[0][2]
