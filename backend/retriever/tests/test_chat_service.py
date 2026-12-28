"""The chat service end to end over real gRPC, with the model, the embeddings
and Qdrant replaced by fakes. Covers: saved context, deleting a chat, and the
shared service token."""

import asyncio
import importlib
import sys
import types

import grpc
import pytest
import pytest_asyncio

from qdrant_store import delete_message_points
import chat_pb2
import chat_pb2_grpc

# ---------- Fakes, installed only while the service modules are imported ----------

indexed: dict[str, dict] = {}   # message_id -> {"user_id", "conversation_id"}
deleted_calls: list[tuple] = []
retrieved: list[dict] = []      # what the fake search returns next
fail_index_delete = {"on": False}
doc_hits: list[dict] = []       # what the fake document search returns next
doc_states: dict[str, str] = {}  # document id -> "ready"/"processing"/"missing" (default ready)


def _fake_modules():
    store = types.ModuleType("qdrant_store")
    store.create_collection = lambda: None
    store.COLLECTION_NAME = "chat_messages"
    store.client = object()

    def store_message(user_id, conversation_id, role, content, message_id=None):
        indexed[message_id] = {"user_id": user_id, "conversation_id": conversation_id}
        return message_id

    def delete_points(user_id, conversation_id):
        if fail_index_delete["on"]:
            raise RuntimeError("qdrant down")
        deleted_calls.append((user_id, conversation_id))
        for key in [
            k for k, v in indexed.items()
            if v["user_id"] == user_id and v["conversation_id"] == conversation_id
        ]:
            del indexed[key]

    def delete_message_points(message_ids):
        for message_id in message_ids:
            indexed.pop(message_id, None)

    store.store_message = store_message
    store.delete_conversation_points = delete_points
    store.delete_message_points = delete_message_points

    retrieval = types.ModuleType("retrieval")
    retrieval.retrieve_messages = lambda **kwargs: list(retrieved)
    retrieval.strip_hidden_characters = lambda text: text
    llm = types.ModuleType("llm")

    async def stream_response(query, results, history, documents=None, **options):
        for piece in ["Hel", "lo"]:
            yield piece

    llm.stream_response = stream_response

    doc_retrieval = types.ModuleType("doc_retrieval")
    doc_retrieval.document_states = lambda user_id, ids: {
        i: doc_states.get(i, "ready") for i in ids
    }
    doc_retrieval.retrieve_document_chunks = lambda **kwargs: list(doc_hits)

    embeddings = types.ModuleType("embeddings")
    embeddings.embed_query = lambda text: {"dense": [1.0], "sparse": {"indices": [], "values": []}}
    embeddings.warm_up = lambda: None

    return {
        "qdrant_store": store,
        "retrieval": retrieval,
        "llm": llm,
        "doc_retrieval": doc_retrieval,
        "embeddings": embeddings,
    }


def _import_service():
    # doc_summary imports llm and doc_retrieval, so it must not keep the fakes
    names = ["qdrant_store", "chat_spaces", "retrieval", "llm", "doc_retrieval", "doc_summary", "embeddings", "chat_title", "journal_update", "understand", "study_calls", "study_gen", "study_scope", "study_ask", "study_quiz", "study_typed", "study_guide", "temporary_chat", "spending_types", "user_erase", "turn", "main"]
    # turn is a package: its modules (turn.answer, ...) must be fresh copies too
    names += [n for n in sys.modules if n.startswith("turn.")]
    saved = {n: sys.modules.get(n) for n in names}

    for n in names:
        sys.modules.pop(n, None)

    sys.modules.update(_fake_modules())

    try:
        main = importlib.import_module("main")
        main.turn_module = sys.modules["turn"]
    finally:
        # Also the turn.* modules this import loaded for the first time
        for n in set(names) | {n for n in sys.modules if n.startswith("turn.")}:
            sys.modules.pop(n, None)
            if saved.get(n) is not None:
                sys.modules[n] = saved[n]

    return main


service = _import_service()

import repository  # noqa: E402
from database import Base, engine, migrate_schema  # noqa: E402

TOKEN = "s3cret-token"


@pytest_asyncio.fixture
async def stubs():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    indexed.clear()
    deleted_calls.clear()
    retrieved.clear()
    doc_hits.clear()
    doc_states.clear()
    fail_index_delete["on"] = False

    server = grpc.aio.server(interceptors=service.server_interceptors(TOKEN))
    chat_pb2_grpc.add_ChatServiceServicer_to_server(service.ChatServicer(), server)
    chat_pb2_grpc.add_HistoryServiceServicer_to_server(service.HistoryServicer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()

    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    yield (
        chat_pb2_grpc.ChatServiceStub(channel),
        chat_pb2_grpc.HistoryServiceStub(channel),
        [("authorization", f"Bearer {TOKEN}")],
    )

    await channel.close()
    await server.stop(None)


async def ask(chat, auth, user, conversation, query):
    events = []
    async for event in chat.Chat(
        chat_pb2.ChatRequest(user_id=user, conversation_id=conversation, query=query),
        metadata=auth,
    ):
        events.append(event)
    return events


async def settle():
    """Wait for the service's background tasks (indexing), however long they take."""
    background = service.turn_module.jobs._background

    while background:
        await asyncio.gather(*list(background), return_exceptions=True)
        await asyncio.sleep(0)  # let the finished ones leave the set


def related(message_id="old-1", content="we talked about cats"):
    return {
        "id": message_id,
        "score": 0.83,
        "payload": {"role": "user", "content": content, "timestamp": "2026-11-01T10:00:00+00:00"},
    }


# ---------- Saved context ----------

@pytest.mark.asyncio
async def test_related_messages_are_stored_with_the_answer(stubs):
    chat, history, auth = stubs
    retrieved.append(related())

    await ask(chat, auth, "u1", "conv-0001-aaaa", "tell me about cats")

    page = await history.ListMessages(
        chat_pb2.ListMessagesRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
        metadata=auth,
    )
    user_msg, answer = page.messages

    assert answer.content == "Hello"
    assert [m.content for m in answer.context] == ["we talked about cats"]
    assert answer.context[0].similarity == pytest.approx(0.83, abs=1e-4)
    assert answer.context[0].role == chat_pb2.ROLE_USER
    assert answer.context[0].created_at.seconds > 0
    assert list(user_msg.context) == []


@pytest.mark.asyncio
async def test_context_is_encrypted_in_the_database(stubs):
    chat, _, auth = stubs
    retrieved.append(related(content="very private words"))

    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")

    with engine.connect() as connection:
        raw = connection.exec_driver_sql("SELECT content, context FROM messages").fetchall()
    assert raw
    for content, context in raw:
        assert "private" not in (content or "") + (context or "")


@pytest.mark.asyncio
async def test_answers_without_context_and_old_rows_come_back_empty(stubs):
    chat, history, auth = stubs

    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")
    # A row written before the column existed has NULL there
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE messages SET context = NULL")

    page = await history.ListMessages(
        chat_pb2.ListMessagesRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
        metadata=auth,
    )

    assert all(list(m.context) == [] for m in page.messages)


def test_migrate_adds_the_column_to_an_old_database():
    with engine.begin() as c:
        c.exec_driver_sql("DROP TABLE IF EXISTS messages")
        c.exec_driver_sql(
            "CREATE TABLE messages (id VARCHAR PRIMARY KEY, conversation_id VARCHAR, "
            "role VARCHAR, content TEXT, created_at DATETIME)"
        )

    migrate_schema()
    migrate_schema()  # safe to run twice

    with engine.connect() as c:
        columns = {r[1] for r in c.exec_driver_sql("PRAGMA table_info(messages)")}

    assert "context" in columns
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


# ---------- Qdrant and SQLite share one id ----------

@pytest.mark.asyncio
async def test_search_index_uses_the_same_ids_as_the_database(stubs):
    chat, _, auth = stubs

    events = await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")
    await settle()

    done = events[-1].done

    assert set(indexed) == {done.user_message_id, done.assistant_message_id}


# ---------- Delete ----------

@pytest.mark.asyncio
async def test_delete_removes_messages_and_index_entries(stubs):
    chat, history, auth = stubs

    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")
    await ask(chat, auth, "u1", "conv-0002-bbbb", "other chat")
    await settle()
    assert len(indexed) == 4

    await history.DeleteConversation(
        chat_pb2.DeleteConversationRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
        metadata=auth,
    )

    listing = await history.ListConversations(
        chat_pb2.ListConversationsRequest(user_id="u1"), metadata=auth
    )
    assert [c.id for c in listing.conversations] == ["conv-0002-bbbb"]
    assert deleted_calls == [("u1", "conv-0001-aaaa")]
    assert {v["conversation_id"] for v in indexed.values()} == {"conv-0002-bbbb"}

    with engine.connect() as c:
        left = c.exec_driver_sql("SELECT DISTINCT conversation_id FROM messages").fetchall()
    assert left == [("conv-0002-bbbb",)]

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await history.ListMessages(
            chat_pb2.ListMessagesRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
            metadata=auth,
        )
    assert error.value.code() == grpc.StatusCode.NOT_FOUND


@pytest.mark.asyncio
async def test_cannot_delete_someone_elses_chat(stubs):
    chat, history, auth = stubs
    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await history.DeleteConversation(
            chat_pb2.DeleteConversationRequest(user_id="intruder", conversation_id="conv-0001-aaaa"),
            metadata=auth,
        )

    assert error.value.code() == grpc.StatusCode.NOT_FOUND
    assert deleted_calls == []
    assert repository.conversation_exists("conv-0001-aaaa")


@pytest.mark.asyncio
async def test_deleting_twice_reports_not_found(stubs):
    chat, history, auth = stubs
    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")
    request = chat_pb2.DeleteConversationRequest(user_id="u1", conversation_id="conv-0001-aaaa")

    await history.DeleteConversation(request, metadata=auth)

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await history.DeleteConversation(request, metadata=auth)

    assert error.value.code() == grpc.StatusCode.NOT_FOUND


@pytest.mark.asyncio
async def test_if_the_index_is_down_nothing_is_deleted(stubs):
    chat, history, auth = stubs
    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")
    fail_index_delete["on"] = True

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await history.DeleteConversation(
            chat_pb2.DeleteConversationRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
            metadata=auth,
        )

    assert error.value.code() == grpc.StatusCode.UNAVAILABLE
    assert repository.conversation_exists("conv-0001-aaaa")


@pytest.mark.asyncio
async def test_a_deleted_chat_is_not_re_indexed(stubs):
    chat, _, auth = stubs
    await ask(chat, auth, "u1", "conv-0001-aaaa", "hi")
    await settle()
    await asyncio.to_thread(repository.delete_conversation, "u1", "conv-0001-aaaa")
    indexed.clear()

    await service.turn_module.memory._index("u1", "conv-0001-aaaa", "user", "late", "late-id")

    assert indexed == {}


# ---------- Service token ----------

@pytest.mark.asyncio
@pytest.mark.parametrize("metadata", [[], [("authorization", "Bearer wrong")]])
async def test_calls_without_the_right_token_are_refused(stubs, metadata):
    chat, history, _ = stubs

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await history.ListConversations(
            chat_pb2.ListConversationsRequest(user_id="u1"), metadata=metadata
        )
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await ask(chat, metadata, "u1", "conv-0001-aaaa", "hi")
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED

    assert not repository.conversation_exists("conv-0001-aaaa")


# ---------- Documents (step 5) ----------

DOC = "11111111-1111-4111-8111-111111111111"


def document_request(document_ids):
    return chat_pb2.ChatRequest(
        user_id="u1",
        conversation_id="conv-0001-aaaa",
        query="what was revenue",
        document_ids=document_ids,
    )


@pytest.mark.asyncio
async def test_document_excerpts_are_stored_with_the_answer_and_listed_in_history(stubs):
    chat, history, auth = stubs
    doc_hits.append({
        "id": "chunk-1",
        "score": 0.81,
        "payload": {
            "document_id": DOC,
            "filename": "report.pdf",
            "chunk_index": 2,
            "section_title": "Results",
            "page": 3,
            "content": "Revenue was five.",
            "role": None,
            "timestamp": "2026-11-01T10:00:00+00:00",
        },
    })

    events = [e async for e in chat.Chat(document_request([DOC]), metadata=auth)]

    live = events[0].context.messages[0]
    assert (live.document_id, live.filename, live.page) == (DOC, "report.pdf", 3)

    page = await history.ListMessages(
        chat_pb2.ListMessagesRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
        metadata=auth,
    )
    saved = page.messages[1].context[0]

    assert (saved.document_id, saved.filename, saved.chunk_index) == (DOC, "report.pdf", 2)
    assert (saved.section_title, saved.page, saved.content) == ("Results", 3, "Revenue was five.")


@pytest.mark.asyncio
async def test_a_document_that_is_not_ready_saves_nothing(stubs):
    chat, history, auth = stubs
    doc_states[DOC] = "processing"

    with pytest.raises(grpc.aio.AioRpcError) as error:
        async for _ in chat.Chat(document_request([DOC]), metadata=auth):
            pass

    assert error.value.code() == grpc.StatusCode.FAILED_PRECONDITION

    page = await history.ListMessages(
        chat_pb2.ListMessagesRequest(user_id="u1", conversation_id="conv-0001-aaaa"),
        metadata=auth,
    )
    assert list(page.messages) == []


# ---------- One log line per refused call ----------

@pytest.mark.asyncio
async def test_a_refused_call_is_logged_once_without_the_question(stubs, caplog):
    chat, _, auth = stubs
    question = "x" * (service.MAX_QUERY_CHARS + 1)

    with caplog.at_level("WARNING", logger=service.logger.name):
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await ask(chat, auth, "u1", "conv-0001-aaaa", question)

    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    refused = [r for r in caplog.records if "refused" in r.getMessage()]
    assert len(refused) == 1
    assert "Chat refused: INVALID_ARGUMENT user=u1" in refused[0].getMessage()
    assert question not in caplog.text


@pytest.mark.asyncio
async def test_a_call_with_a_bad_token_is_logged(stubs, caplog):
    _, history, _ = stubs

    with caplog.at_level("WARNING", logger=service.logger.name):
        with pytest.raises(grpc.aio.AioRpcError):
            await history.ListConversations(
                chat_pb2.ListConversationsRequest(user_id="u1"), metadata=[]
            )

    assert "ListConversations refused: UNAUTHENTICATED" in caplog.text


@pytest.mark.asyncio
async def test_a_successful_call_logs_no_refusal(stubs, caplog):
    _, history, auth = stubs

    with caplog.at_level("WARNING", logger=service.logger.name):
        await history.ListConversations(
            chat_pb2.ListConversationsRequest(user_id="u1"), metadata=auth
        )

    assert "refused" not in caplog.text


# ---------- Erasing a deleted document ----------

@pytest.mark.asyncio
async def test_erase_document_changes_only_the_callers_chats(stubs):
    _, history, auth = stubs
    repository.get_or_create_conversation("u1", "conv-erase-0001", "q")
    repository.add_message("conv-erase-0001", "user", "q", attachments=[
        {"document_id": "doc-1", "filename": "private.pdf"}])

    other = await history.EraseDocument(
        chat_pb2.EraseDocumentRequest(user_id="u2", document_id="doc-1"), metadata=auth)
    mine = await history.EraseDocument(
        chat_pb2.EraseDocumentRequest(user_id="u1", document_id="doc-1"), metadata=auth)

    assert (other.messages, mine.messages) == (0, 1)


@pytest.mark.asyncio
async def test_erase_document_needs_ids_and_the_token(stubs):
    _, history, auth = stubs

    with pytest.raises(grpc.aio.AioRpcError) as missing:
        await history.EraseDocument(chat_pb2.EraseDocumentRequest(user_id="u1"), metadata=auth)
    with pytest.raises(grpc.aio.AioRpcError) as unauthorised:
        await history.EraseDocument(
            chat_pb2.EraseDocumentRequest(user_id="u1", document_id="d"), metadata=[])

    assert missing.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    assert unauthorised.value.code() == grpc.StatusCode.UNAUTHENTICATED
