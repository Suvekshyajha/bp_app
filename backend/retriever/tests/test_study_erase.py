"""Deleting a document also deletes the study cards made from it."""

import asyncio
from datetime import datetime, timezone

import grpc
import pytest

import chat_pb2
import chat_pb2_grpc
import records_client
import records_pb2
from database import Base, engine, migrate_schema
from main import HistoryServicer


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


def today():
    return datetime.now(timezone.utc).date().isoformat()


def save_cards(user, document, count=2):
    cards = [records_pb2.StudyCardInput(chunk_index=i, passage=f"Passage {i}.", question=f"Question {i} of {document}?", answer="Answer.")
             for i in range(count)]

    return records_client.call("SaveStudyCards", records_pb2.SaveStudyCardsRequest(
        user_id=user, document_id=document, source_name="Notes.pdf", cards=cards, today=today()))


def remaining(user, document):
    reply = records_client.call("ListStudyCards", records_pb2.ListStudyCardsRequest(user_id=user, document_id=document, limit=50))

    return [card.question for card in reply.cards]


def erase(user, document):
    async def run():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                return await chat_pb2_grpc.HistoryServiceStub(channel).EraseDocument(
                    chat_pb2.EraseDocumentRequest(user_id=user, document_id=document))
        finally:
            await server.stop(None)

    return asyncio.run(run())


def test_erasing_a_document_deletes_its_cards_and_only_its_cards():
    save_cards("u1", "doc-a")
    save_cards("u1", "doc-b")
    save_cards("u2", "doc-a")           # another user's cards for a document with the same id

    erase("u1", "doc-a")

    assert remaining("u1", "doc-a") == []
    assert len(remaining("u1", "doc-b")) == 2
    assert len(remaining("u2", "doc-a")) == 2


def test_erasing_a_document_that_has_no_cards_is_fine_and_can_be_repeated():
    erase("u1", "doc-none")
    erase("u1", "doc-none")


def test_with_records_away_the_erase_is_unavailable_so_the_delete_can_be_tried_again(relay_rig):
    save_cards("u1", "doc-a")
    relay_rig.point_at("127.0.0.1:1")

    with pytest.raises(grpc.RpcError) as error:
        erase("u1", "doc-a")

    assert error.value.code() == grpc.StatusCode.UNAVAILABLE

    relay_rig.point_at()
    assert len(remaining("u1", "doc-a")) == 2
    erase("u1", "doc-a")                 # the retry
    assert remaining("u1", "doc-a") == []
