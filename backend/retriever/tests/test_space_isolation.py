"""What a chat turn may use, by space: whole turns against a real (in-process) Qdrant.

Every document and message is about the same thing, so only the user and the space can keep them apart. Bob has
a space with the very same id as one of Alice's."""

import asyncio
import math

import pytest
from qdrant_client import QdrantClient, models

import doc_retrieval
import qdrant_store
import repository
import retrieval
import turn
from common.settings import CHUNKS_COLLECTION, DENSE_DIM
from conftest import drain_background
from test_doc_retrieval_local_qdrant import chunk_point

S1, S2 = "11111111-2222-4333-8444-555555555555", "22222222-2222-4333-8444-555555555555"
ALICE, BOB = "alice", "bob"
# name -> (user, space); each has one document "doc-<name>" and one older chat "chat-<name>"
PLACES = {"one": (ALICE, S1), "two": (ALICE, S2), "none": (ALICE, ""), "bob": (BOB, S1)}


def vectors(similarity=1.0):
    dense = [similarity, math.sqrt(1 - similarity ** 2)] + [0.0] * (DENSE_DIM - 2)

    return {"dense": dense, "sparse": {"indices": [1], "values": [1.0]}}


@pytest.fixture(autouse=True)
def stored(session_factory, monkeypatch, model):
    local = QdrantClient(":memory:")

    for module in (qdrant_store, retrieval, doc_retrieval):
        monkeypatch.setattr(module, "client", local)

    monkeypatch.setattr(doc_retrieval, "_collection_exists", lambda: True)
    monkeypatch.setattr(qdrant_store, "embed_messages", lambda texts: [vectors() for _ in texts])
    qdrant_store.create_collection()
    local.create_collection(
        collection_name=CHUNKS_COLLECTION,
        vectors_config={"dense": models.VectorParams(size=DENSE_DIM, distance=models.Distance.COSINE)},
        sparse_vectors_config={"sparse": models.SparseVectorParams()},
    )
    asks_like(monkeypatch, 1.0)

    for number, (name, (user, space)) in enumerate(PLACES.items()):
        point = chunk_point(number, user, f"doc-{name}", f"{name}.txt", 0, vectors()["dense"], 1, f"text of {name}")
        if space:
            point.payload["space_id"] = space
        local.upsert(collection_name=CHUNKS_COLLECTION, points=[point], wait=True)

        repository.get_or_create_conversation(user, f"chat-{name}", name, space)
        message = repository.add_message(f"chat-{name}", "user", f"I said {name}")
        asyncio.run(turn.memory._index(user, f"chat-{name}", "user", f"I said {name}", message))

    yield local
    local.close()


def asks_like(monkeypatch, similarity):
    """How close the question is to everything stored."""

    monkeypatch.setattr(turn.search, "embed_query", lambda text: vectors(similarity))
    monkeypatch.setattr(retrieval, "embed_query", lambda text: vectors(similarity))


def ask(model, user=ALICE, chat="new-chat", **options):
    """One question; the documents, file names and older chats the model was given."""

    async def go():
        async for _ in turn.run_turn(user, chat, "what is this about", **options):
            pass
        await drain_background()

    asyncio.run(go())
    given = model.calls[-1]

    return (
        {item["payload"]["document_id"].removeprefix("doc-") for item in given["documents"] or []},
        {name.removesuffix(".txt") for name in given["available_documents"] or []},
        {item["payload"]["conversation_id"].removeprefix("chat-") for item in given["context"] or []
         if "document_id" not in item["payload"]},
    )


@pytest.mark.parametrize("user, space, seen", [
    (ALICE, S1, {"one"}),
    (ALICE, S2, {"two"}),
    (ALICE, "", {"one", "two", "none"}),
    (BOB, S1, {"bob"}),
    (BOB, S2, set()),
    (BOB, "", {"bob"}),
])
def test_a_turn_uses_only_the_users_own_things_in_its_space(model, user, space, seen):
    assert ask(model, user, space_id=space) == (seen, seen, seen)


def test_the_chats_own_space_wins_over_the_one_in_the_message(model):
    ask(model, chat="mine", space_id=S1)

    for named in (S2, ""):
        documents, names, _ = ask(model, chat="mine", space_id=named)
        assert (documents, names) == ({"one"}, {"one"})

    assert repository.conversation_space(ALICE, "mine") == S1


def test_a_chat_that_moved_uses_its_new_space(model):
    ask(model, chat="mine", space_id=S1)
    repository.set_conversation_space(ALICE, "mine", S2)

    assert ask(model, chat="mine")[0] == {"two"}


def test_ticked_documents_are_used_whatever_the_space(model):
    documents, names, _ = ask(model, space_id=S1, document_ids=["doc-two"])

    assert (documents, names) == ({"two"}, set())


def test_another_users_document_cannot_be_ticked(model):
    with pytest.raises(turn.DocumentNotFound):
        ask(model, space_id=S1, document_ids=["doc-bob"])

    assert model.calls == []


def test_the_second_looser_search_stays_in_the_space(model, monkeypatch):
    asks_like(monkeypatch, 0.4)  # under the first cutoff, over the retry's

    assert ask(model, chat="a", space_id=S1)[0] == {"one"}
    assert ask(model, chat="b")[0] == {"one", "two", "none"}


def test_each_part_of_a_split_question_stays_in_the_space():
    state = {
        "user_id": ALICE, "query": "a and b", "library": [{"document_id": "doc-one", "filename": "one.txt"}],
        "part": {"question": "a", "document_ids": None, "label": "a"}, "part_index": 0, "part_total": 2, "space_id": S1,
    }
    found = asyncio.run(turn.planning.node_retrieve_part(state))["part_results"][0]["results"]

    assert {item["payload"]["document_id"] for item in found} == {"doc-one"}


def test_with_an_empty_space_nothing_is_borrowed_from_elsewhere(model):
    empty = "33333333-2222-4333-8444-555555555555"

    assert ask(model, space_id=empty) == (set(), set(), set())
