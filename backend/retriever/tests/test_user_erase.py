"""Deleting an account: nothing of the user is left here, and another user loses nothing."""

import json
import uuid
from types import SimpleNamespace

import grpc
import pytest
from qdrant_client import QdrantClient, models
from sqlalchemy import DateTime

import chat_pb2
import doc_summary
import facts_store
import main
import qdrant_store
import study_gen
import study_guide
import temporary_chat
import user_erase
from common.settings import DENSE_DIM
from database import Base
from models import Conversation, Fact, FactProposal, FactSource, GraphThread, Message


@pytest.fixture(autouse=True)
def index(monkeypatch):
    local = QdrantClient(":memory:")
    monkeypatch.setattr(qdrant_store, "client", local)
    monkeypatch.setattr(facts_store, "client", local)
    qdrant_store.create_collection()
    facts_store.create_facts_collection()
    yield local
    local.close()


def fill(db, index, user):
    db.add(Conversation(id=f"{user}-chat", user_id=user, title="t"))
    db.flush()
    db.add_all([
        Message(id=f"{user}-m", conversation_id=f"{user}-chat", role="user", content="secret"),
        Fact(id=f"{user}-f", user_id=user, content="likes tea"),
        FactProposal(thread_id=f"{user}-t", user_id=user, conversation_id=f"{user}-chat", message_id=f"{user}-m", items="[]"),
        GraphThread(thread_id=f"{user}-t", data="{}"),
    ])
    db.flush()
    db.add(FactSource(fact_id=f"{user}-f", message_id=f"{user}-m", conversation_id=f"{user}-chat"))
    db.commit()
    index.upsert(qdrant_store.COLLECTION_NAME, [models.PointStruct(
        id=str(uuid.uuid4()), payload={"user_id": user, "content": "secret"},
        vector={"dense": [1.0] + [0.0] * (DENSE_DIM - 1)},
    )])
    facts_store.upsert_fact_point(str(uuid.uuid4()), user, [1.0] + [0.0] * (DENSE_DIM - 1))


def left(db, index):
    """Every row of every table, as text, and the users in the search index."""

    db.expire_all()
    rows = {
        table.name: sorted(json.dumps([str(value) for column, value in zip(table.columns, row) if not isinstance(column.type, DateTime)])
                           for row in db.execute(table.select()))
        for table in Base.metadata.sorted_tables
    }
    points = [
        (one.name, point.payload["user_id"])
        for one in index.get_collections().collections for point in index.scroll(one.name, limit=100)[0]
    ]
    return rows, sorted(points)


def test_only_the_users_own_data_goes_from_every_table_and_the_index(db, index):
    fill(db, index, "bob")
    before = left(db, index)
    fill(db, index, "alice")
    assert all(len(rows) == 2 for rows in left(db, index)[0].values()), "a new table: fill it here and erase it"

    user_erase.erase_stored("alice")

    assert left(db, index) == before
    user_erase.erase_stored("alice")  # safe to repeat
    assert left(db, index) == before


def test_when_the_index_is_down_the_rows_stay_for_the_next_try(db, index, monkeypatch):
    fill(db, index, "alice")
    before = left(db, index)

    with monkeypatch.context() as patch:
        def down(user_id):
            raise ConnectionError
        patch.setattr(qdrant_store, "delete_user_points", down)
        with pytest.raises(ConnectionError):
            user_erase.erase_stored("alice")

    assert left(db, index) == before


def test_what_is_kept_in_memory_goes_too():
    doc_summary._cache[("alice", "d", "x")] = doc_summary._cache[("bob", "d", "x")] = "text"
    study_gen._asked_before[("alice", "cards", ("d",))] = study_gen._asked_before[("bob", "cards", ("d",))] = ["q"]
    study_guide._kept[("alice", "d", "h")] = study_guide._kept[("bob", "d", "h")] = {}

    temporary_chat._chats[("alice", "c")] = temporary_chat._Chat()
    temporary_chat._chats[("bob", "c")] = temporary_chat._Chat()

    user_erase.forget_kept("alice")

    for kept in (doc_summary._cache, study_gen._asked_before, study_guide._kept, temporary_chat._chats):
        assert [key[0] for key in kept] == ["bob"]
    for module in (doc_summary, study_gen, study_guide, temporary_chat):
        module.forget("bob")


class Aborted(Exception):
    pass


async def call(user_id):
    async def abort(code, text):
        raise Aborted(code)

    return await main.HistoryServicer().EraseUser(chat_pb2.EraseUserRequest(user_id=user_id), SimpleNamespace(abort=abort))


@pytest.mark.asyncio
async def test_the_call(db, index, monkeypatch):
    fill(db, index, "alice")
    await call("alice")
    assert not any(left(db, index)[0].values()) and left(db, index)[1] == []

    with pytest.raises(Aborted) as error:
        await call("")
    assert error.value.args[0] == grpc.StatusCode.INVALID_ARGUMENT

    def down(user_id):
        raise ConnectionError
    monkeypatch.setattr(qdrant_store, "delete_user_points", down)
    with pytest.raises(Aborted) as error:
        await call("alice")
    assert error.value.args[0] == grpc.StatusCode.UNAVAILABLE
