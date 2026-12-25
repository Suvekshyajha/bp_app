"""GenerateStudyCards over a real in-process gRPC server, saving into the real records service."""

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import grpc
import pytest

import chat_pb2
import chat_pb2_grpc
import records_client
import records_pb2
import study_gen
from main import HistoryServicer

TEXT = "Photosynthesis turns light, water and carbon dioxide into sugar inside the leaves of green plants. " * 4
QUOTE = "turns light, water and carbon dioxide into sugar"


def today():
    return datetime.now(timezone.utc).date().isoformat()


def item(n=0):
    return {"id": f"p{n}", "score": 1.0, "payload": {
        "document_id": "doc1", "filename": "Biology.pdf", "chunk_index": n, "section_title": "", "page": n + 1,
        "chunk_type": "text", "content": TEXT, "timestamp": None}}


class FakeModel:
    def __init__(self, reply):
        self.reply, self.calls, self.create_reply = reply, 0, None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.calls += 1
        reply = self.create_reply(self.calls) if self.create_reply else self.reply
        if isinstance(self.reply, Exception):
            raise self.reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
                               model=kwargs["model"], usage=None)


@pytest.fixture
def world(monkeypatch):
    state = SimpleNamespace(documents={"doc1": [item(0), item(1)]})

    def read(user_id, ids, max_chars):
        found = {i: state.documents[i] for i in ids if user_id == "u1" and i in state.documents}

        return [{"document_id": i, "items": items, "total_chunks": len(items), "complete": True} for i, items in found.items()]

    monkeypatch.setattr(study_gen.doc_retrieval, "read_document_chunks", read)
    state.use = lambda reply: monkeypatch.setattr(study_gen.llm, "async_client", FakeModel(reply))
    state.use(json.dumps([
        {"chunk": 1, "question": "What does photosynthesis make?", "summary": "Sugar.", "topic": "Plants", "quote": QUOTE},
        {"chunk": 2, "question": "Where does it happen?", "summary": "In the leaves.", "quote": QUOTE},
    ]))

    return state


def call(work):
    async def run():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                return await work(chat_pb2_grpc.HistoryServiceStub(channel))
        finally:
            await server.stop(None)

    return asyncio.run(run())


def generate(stub, user="u1", document="doc1", count=2, day=None):
    return stub.GenerateStudyCards(chat_pb2.GenerateStudyCardsRequest(
        user_id=user, document_id=document, count=count, today=day or today()))


async def refused(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code(), error.value.details()


def stored(user="u1"):
    reply = records_client.call("DueStudyCards", records_pb2.DueStudyCardsRequest(user_id=user, today=today(), limit=50))

    return sorted(reply.cards, key=lambda c: c.chunk_index)


def test_cards_are_made_saved_and_come_back_with_their_source(world):
    reply = call(lambda stub: generate(stub))

    assert (reply.saved, reply.skipped, reply.document_name) == (2, 0, "Biology.pdf")
    first = stored()[0]
    assert (first.document_id, first.source_name, first.chunk_index, first.page) == ("doc1", "Biology.pdf", 0, 1)
    assert first.passage == TEXT.split(". ")[0] + "." and first.question == "What does photosynthesis make?"
    assert (first.answer, first.topic, first.origin) == ("**Sugar.**", "Plants", "notes")


def test_several_documents_are_used_and_named(world):
    world.documents["doc2"] = [item(0)]
    model = study_gen.llm.async_client
    first = json.loads(model.reply)
    model.create_reply = lambda n: json.dumps([{**card, "question": card["question"] if n == 1 else f"How do plants {word} sunlight?"}
                                               for card, word in zip(first, ("capture", "store"))])

    reply = call(lambda stub: stub.GenerateStudyCards(chat_pb2.GenerateStudyCardsRequest(
        user_id="u1", document_ids=["doc1", "doc2", "doc1"], count=4, today=today())))

    assert list(reply.document_names) == ["Biology.pdf", "Biology.pdf"]
    assert {c.document_id for c in stored()} == {"doc1", "doc2"}


def test_more_than_five_documents_are_refused(world):
    code, _ = call(lambda stub: refused(stub.GenerateStudyCards(chat_pb2.GenerateStudyCardsRequest(
        user_id="u1", document_ids=list("abcdef"), count=4, today=today()))))

    assert code == grpc.StatusCode.INVALID_ARGUMENT


def test_generating_again_adds_no_duplicates(world):
    call(lambda stub: generate(stub))
    again = call(lambda stub: generate(stub))

    assert (again.saved, again.skipped) == (0, 2)
    assert len(stored()) == 2


def test_another_users_document_is_not_found_and_the_model_is_never_asked(world):
    code, _ = call(lambda stub: refused(generate(stub, user="u2")))

    assert code == grpc.StatusCode.NOT_FOUND
    assert study_gen.llm.async_client.calls == 0


def test_a_document_with_too_little_text_is_not_found(world):
    world.documents["tiny"] = [{**item(0), "payload": {**item(0)["payload"], "content": "Hello."}}]

    code, details = call(lambda stub: refused(generate(stub, document="tiny")))

    assert code == grpc.StatusCode.NOT_FOUND and "text" in details.lower()


def test_a_model_that_writes_prose_is_a_plain_failed_precondition_and_nothing_is_saved(world):
    world.use("Sure, here are some questions!")

    code, details = call(lambda stub: refused(generate(stub)))

    assert code == grpc.StatusCode.FAILED_PRECONDITION and details == "Could not make flashcards from these notes."
    assert stored() == []


def test_the_model_being_down_is_unavailable(world):
    world.use(RuntimeError("down"))

    code, _ = call(lambda stub: refused(generate(stub)))

    assert code == grpc.StatusCode.UNAVAILABLE


def test_records_being_away_is_unavailable(world, relay_rig):
    relay_rig.point_at("127.0.0.1:1")

    code, _ = call(lambda stub: refused(generate(stub)))

    assert code == grpc.StatusCode.UNAVAILABLE


def test_a_day_far_from_now_is_invalid_and_missing_fields_are_refused(world):
    assert call(lambda stub: refused(generate(stub, day="2100-01-01")))[0] == grpc.StatusCode.INVALID_ARGUMENT
    assert call(lambda stub: refused(generate(stub, user="")))[0] == grpc.StatusCode.INVALID_ARGUMENT
    assert call(lambda stub: refused(generate(stub, document="")))[0] == grpc.StatusCode.INVALID_ARGUMENT
    assert stored() == []


def test_the_count_is_kept_between_1_and_20(world):
    world.use(json.dumps([{"chunk": 1, "question": f"Question number {i} about it?", "summary": "Sugar.", "quote": QUOTE}
                          for i in range(30)]))

    reply = call(lambda stub: generate(stub, count=500))

    assert reply.saved <= 20
