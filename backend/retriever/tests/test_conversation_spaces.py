"""Chats in spaces: the tag on the chat and on its indexed messages, filtering, moving, and clearing a space.

The search index is a real (in-process) Qdrant; only the embeddings are made by hand (every text is alike, so
only the space and the user can tell messages apart)."""

import asyncio

import grpc
import pytest
from qdrant_client import QdrantClient

import chat_pb2
import chat_spaces
import qdrant_store
import repository
import retrieval
import turn
from common.settings import DENSE_DIM
from conftest import drain_background
from database import engine, migrate_schema
from test_grpc import running_server

Code = grpc.StatusCode
S1 = "11111111-2222-4333-8444-555555555555"
S2 = "22222222-2222-4333-8444-555555555555"
VECTORS = {"dense": [1.0] + [0.0] * (DENSE_DIM - 1), "sparse": {"indices": [1], "values": [1.0]}}


@pytest.fixture(autouse=True)
def index(session_factory, monkeypatch):
    local = QdrantClient(":memory:")
    monkeypatch.setattr(qdrant_store, "client", local)
    monkeypatch.setattr(retrieval, "client", local)
    monkeypatch.setattr(qdrant_store, "embed_messages", lambda texts: [VECTORS for _ in texts])
    monkeypatch.setattr(retrieval, "embed_query", lambda text: VECTORS)
    qdrant_store.create_collection()

    yield local
    local.close()


def add(chat, space="", user="alice", text=None, indexed=True):
    """A chat with one indexed message; the message's id."""

    assert repository.get_or_create_conversation(user, chat, chat, space)
    message_id = repository.add_message(chat, "user", text or f"said in {chat}")

    if indexed:
        asyncio.run(turn.memory._index(user, chat, "user", text or f"said in {chat}", message_id))

    return message_id


def tags(index, chat):
    points, _ = index.scroll(collection_name=qdrant_store.COLLECTION_NAME, limit=100)
    found = [p.payload for p in points if p.payload["conversation_id"] == chat]
    assert found

    return {payload.get("space_id", "-") for payload in found}


def listed(user="alice", space=""):
    return {item["id"]: item["space_id"] for item in repository.list_conversations(user, 20, None, space)[0]}


def found(user="alice", **more):
    return {hit["payload"]["conversation_id"] for hit in retrieval.retrieve_messages("q", user, limit=20, **more)}


def _call(method, request):
    """The reply, or the error. It is caught inside: running_server stops its server only when nothing escapes."""

    async def scenario():
        async with running_server() as (_, history):
            try:
                return await getattr(history, method)(request)
            except grpc.aio.AioRpcError as error:
                return error

    return asyncio.run(scenario())


def history_call(method, request):
    reply = _call(method, request)
    assert not isinstance(reply, grpc.aio.AioRpcError), reply

    return reply


def refused(method, request):
    reply = _call(method, request)
    assert isinstance(reply, grpc.aio.AioRpcError), "it was not refused"

    return reply.code()


def move(chat, space, user="alice"):
    return chat_pb2.MoveConversationRequest(user_id=user, conversation_id=chat, space_id=space)


def test_a_chat_made_in_a_space_stores_it_and_tags_its_messages(index):
    add("chat-one", S1)
    add("chat-none")

    assert listed() == {"chat-one": S1, "chat-none": ""}
    assert (tags(index, "chat-one"), tags(index, "chat-none")) == ({S1}, {"-"})


def test_a_chat_keeps_its_space_when_a_later_message_names_another():
    add("chat-one", S1)
    assert repository.get_or_create_conversation("alice", "chat-one", "again", S2)

    assert listed() == {"chat-one": S1}


def test_a_list_holds_one_space_or_everything_and_only_the_users_own():
    add("chat-one", S1), add("chat-two", S2), add("chat-none"), add("chat-bob", S1, user="bob")

    assert set(listed(space=S1)) == {"chat-one"}
    assert set(listed()) == {"chat-one", "chat-two", "chat-none"}
    assert set(listed("bob", S1)) == {"chat-bob"}


def test_pages_of_one_space_hold_only_that_space():
    for number in range(3):
        add(f"in-{number}", S1, indexed=False), add(f"out-{number}", S2, indexed=False)

    first, cursor = repository.list_conversations("alice", 2, None, S1)
    second, end = repository.list_conversations("alice", 2, cursor, S1)

    assert {item["id"] for item in first + second} == {"in-0", "in-1", "in-2"}
    assert (len(first), end) == (2, None)


def test_memory_search_stays_in_the_space_and_with_the_user():
    add("chat-one", S1), add("chat-two", S2), add("chat-none"), add("chat-bob", S1, user="bob")

    assert found(space_id=S1) == {"chat-one"}
    assert found(space_id=S2) == {"chat-two"}
    assert found() == {"chat-one", "chat-two", "chat-none"}  # as before spaces, untagged messages too
    assert found("bob", space_id=S1) == {"chat-bob"}


def test_the_turns_search_passes_the_space_on():
    add("chat-one", S1), add("chat-two", S2)

    inside = asyncio.run(turn.memory._retrieve("q", "alice", 20, VECTORS, S1))
    everywhere = asyncio.run(turn.memory._retrieve("q", "alice", 20, VECTORS))

    assert {hit["payload"]["conversation_id"] for hit in inside} == {"chat-one"}
    assert len(everywhere) == 2


def test_moving_changes_the_chat_and_its_messages(index):
    add("chat-one", S1), add("chat-two", S1)

    history_call("MoveConversation", move("chat-one", S2))
    assert listed() == {"chat-one": S2, "chat-two": S1}
    assert (tags(index, "chat-one"), tags(index, "chat-two")) == ({S2}, {S1})

    history_call("MoveConversation", move("chat-one", ""))
    assert listed()["chat-one"] == "" and tags(index, "chat-one") == {"-"}


def test_another_users_or_a_missing_chat_is_not_found(index):
    add("chat-one", S1)

    assert refused("MoveConversation", move("chat-one", S2, user="bob")) == Code.NOT_FOUND
    assert refused("MoveConversation", move("nothing", S2)) == Code.NOT_FOUND
    assert listed() == {"chat-one": S1} and tags(index, "chat-one") == {S1}


def test_a_move_that_could_not_reach_the_index_can_be_repeated(index, monkeypatch):
    add("chat-one", S1)
    real = index.set_payload

    def down(*args, **kwargs):
        raise ConnectionError("down")

    monkeypatch.setattr(index, "set_payload", down)
    assert refused("MoveConversation", move("chat-one", S2)) == Code.UNAVAILABLE
    assert listed() == {"chat-one": S2}  # the chat's row is the truth

    monkeypatch.setattr(index, "set_payload", real)
    history_call("MoveConversation", move("chat-one", S2))
    assert tags(index, "chat-one") == {S2}


def test_a_move_while_a_message_is_being_indexed_is_not_lost(index, monkeypatch):
    message_id = add("chat-one", S1, indexed=False)

    def moved_meanwhile(texts):
        chat_spaces.move("alice", "chat-one", S2)  # nothing is in the index yet
        return [VECTORS]

    monkeypatch.setattr(qdrant_store, "embed_messages", moved_meanwhile)
    asyncio.run(turn.memory._index("alice", "chat-one", "user", "text", message_id))

    assert tags(index, "chat-one") == {S2}


def test_a_message_remembered_again_gets_the_chats_space(index):
    message_id = add("chat-one", S1)

    async def forget_and_remember():
        await turn.memory.set_message_forgotten("alice", "chat-one", message_id, True)
        assert found(space_id=S1) == set()
        await turn.memory.set_message_forgotten("alice", "chat-one", message_id, False)
        await drain_background()

    asyncio.run(forget_and_remember())

    assert tags(index, "chat-one") == {S1}


def test_a_continued_chat_stays_in_the_space():
    add("chat-one", S1)
    repository.continue_conversation("alice", "chat-one", "chat-next", "summary")

    assert listed() == {"chat-one": S1, "chat-next": S1}


def test_clearing_a_space_keeps_the_chats(index):
    add("chat-one", S1), add("chat-two", S2), add("chat-bob", S1, user="bob")
    request = chat_pb2.ClearSpaceRequest(user_id="alice", space_id=S1)

    history_call("ClearSpace", request)
    history_call("ClearSpace", request)  # safe to repeat

    assert listed() == {"chat-one": "", "chat-two": S2} and listed("bob") == {"chat-bob": S1}
    assert [tags(index, chat) for chat in ("chat-one", "chat-two", "chat-bob")] == [{"-"}, {S2}, {S1}]


def test_a_clear_that_could_not_reach_the_index_says_so(index, monkeypatch):
    add("chat-one", S1)
    real = index.delete_payload
    request = chat_pb2.ClearSpaceRequest(user_id="alice", space_id=S1)

    def down(*args, **kwargs):
        raise ConnectionError("down")

    monkeypatch.setattr(index, "delete_payload", down)
    assert refused("ClearSpace", request) == Code.UNAVAILABLE

    monkeypatch.setattr(index, "delete_payload", real)
    history_call("ClearSpace", request)
    assert tags(index, "chat-one") == {"-"}


def test_the_service_lists_by_space_and_shows_it():
    add("chat-one", S1), add("chat-two", S2)
    reply = history_call("ListConversations", chat_pb2.ListConversationsRequest(user_id="alice", space_id=S1))

    assert [(item.id, item.space_id) for item in reply.conversations] == [("chat-one", S1)]


def test_what_is_not_a_space_id_or_a_user_is_refused():
    add("chat-one")

    for bad in ("nope", "x" * 5000):
        assert refused("MoveConversation", move("chat-one", bad)) == Code.INVALID_ARGUMENT
        assert refused("ClearSpace", chat_pb2.ClearSpaceRequest(user_id="alice", space_id=bad)) == Code.INVALID_ARGUMENT
        assert refused("ListConversations", chat_pb2.ListConversationsRequest(user_id="alice", space_id=bad)) == Code.INVALID_ARGUMENT

    assert refused("ClearSpace", chat_pb2.ClearSpaceRequest(user_id="alice")) == Code.INVALID_ARGUMENT
    assert refused("ClearSpace", chat_pb2.ClearSpaceRequest(space_id=S1)) == Code.INVALID_ARGUMENT
    assert refused("MoveConversation", move("chat-one", S1, user="")) == Code.INVALID_ARGUMENT


def test_a_chat_message_can_start_a_chat_in_a_space(model):
    async def ask(chat, **more):
        async with running_server() as (service, _):
            request = chat_pb2.ChatRequest(user_id="alice", conversation_id=chat, query="hello", **more)

            try:
                async for _event in service.Chat(request):
                    pass
            except grpc.aio.AioRpcError as error:
                return error.code()

            await drain_background()

    asyncio.run(ask("chat-0001", space_id=S1))
    asyncio.run(ask("chat-0001", space_id=S2))  # the chat exists: its own space stays
    asyncio.run(ask("chat-0002"))

    assert listed() == {"chat-0001": S1, "chat-0002": ""}

    assert asyncio.run(ask("chat-0003", space_id="nope")) == Code.INVALID_ARGUMENT
    assert "chat-0003" not in listed()


def test_an_older_database_gets_the_column_and_keeps_its_chats():
    add("chat-one", indexed=False)

    with engine.begin() as db:
        db.exec_driver_sql("ALTER TABLE conversations DROP COLUMN space_id")

    migrate_schema()
    migrate_schema()

    assert listed() == {"chat-one": ""} and listed(space=S1) == {}


def test_an_existing_collection_gets_the_index_once(monkeypatch):
    from types import SimpleNamespace

    made, schema = [], {"user_id": object()}

    def create(collection_name, field_name, field_schema):
        made.append(field_name)
        schema[field_name] = object()

    monkeypatch.setattr(qdrant_store, "client", SimpleNamespace(
        collection_exists=lambda name: True, create_payload_index=create,
        get_collection=lambda name: SimpleNamespace(payload_schema=schema),
    ))
    qdrant_store.create_collection()
    qdrant_store.create_collection()

    assert made == ["space_id"]
