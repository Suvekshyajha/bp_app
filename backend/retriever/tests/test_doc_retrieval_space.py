"""Document search inside a space, against a real (in-process) Qdrant engine."""

import pytest
from qdrant_client import QdrantClient, models

import doc_retrieval
from common.settings import CHUNKS_COLLECTION
from test_doc_retrieval_local_qdrant import ALICE, BOB, COOKING, chunk_point, question
from turn import search

S1, S2 = "space-1", "space-2"

# One document each, all about the same thing, so only the space can tell them apart
IN_S1, IN_S2, IN_NONE, BOBS_IN_S1 = "doc-s1", "doc-s2", "doc-none", "doc-bob"
DOCUMENTS = [(ALICE, IN_S1, S1), (ALICE, IN_S2, S2), (ALICE, IN_NONE, None), (BOB, BOBS_IN_S1, S1)]


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    local = QdrantClient(":memory:")
    local.create_collection(
        collection_name=CHUNKS_COLLECTION,
        vectors_config={"dense": models.VectorParams(size=4, distance=models.Distance.COSINE)},
        sparse_vectors_config={"sparse": models.SparseVectorParams()},
    )
    points = []

    for number, (user, document, space) in enumerate(DOCUMENTS):
        for index in range(6):  # more than a "small selection", so the search itself runs
            point = chunk_point(
                number * 10 + index, user, document, document + ".txt", index, COOKING, 1, f"{document} part {index}",
            )

            if space:
                point.payload["space_id"] = space

            points.append(point)

    local.upsert(collection_name=CHUNKS_COLLECTION, points=points, wait=True)
    monkeypatch.setattr(doc_retrieval, "client", local)
    monkeypatch.setattr(doc_retrieval, "_collection_exists", lambda: True)

    yield local
    local.close()


def found(document_ids=None, **more):
    results = doc_retrieval.retrieve_document_chunks(question(COOKING, 1), ALICE, document_ids, limit=12, **more)

    return {item["payload"]["document_id"] for item in results}


def listed(user=ALICE, **more):
    return {item["document_id"] for item in doc_retrieval.list_documents(user, **more)}


def keys(query_filter):
    return [condition.key for condition in query_filter.must]


def test_without_a_space_the_filter_is_the_one_it_always_was():
    assert keys(doc_retrieval.build_filter("u1")) == ["user_id", "status"]
    assert doc_retrieval.build_filter("u1", space_id="") == doc_retrieval.build_filter("u1")


def test_a_space_narrows_the_library_but_never_the_ticked_documents():
    assert keys(doc_retrieval.build_filter("u1", None, True, "s1")) == ["user_id", "status", "space_id"]
    assert doc_retrieval.build_filter("u1", ["d1"], True, "s1") == doc_retrieval.build_filter("u1", ["d1"], True)

    with pytest.raises(ValueError):
        doc_retrieval.build_filter("", None, True, "s1")


def test_the_search_stays_in_the_space_and_with_the_user():
    assert found(space_id=S1) == {IN_S1}
    assert found(space_id=S2) == {IN_S2}
    assert found(space_id="space-nobody-has") == set()
    assert found() == {IN_S1, IN_S2, IN_NONE}  # everything of Alice's, nothing of Bob's


def test_ticked_documents_win_over_the_space():
    assert found([IN_S2], space_id=S1) == {IN_S2}
    assert found([], space_id=S1) == set()
    assert found([BOBS_IN_S1], space_id=S1) == set()


def test_the_library_list_stays_in_the_space():
    assert listed(space_id=S1) == {IN_S1}
    assert listed(BOB, space_id=S1) == {BOBS_IN_S1}
    assert listed() == {IN_S1, IN_S2, IN_NONE}


@pytest.mark.asyncio
async def test_the_turns_helpers_pass_the_space_on():
    library = await search._list_library(ALICE, S1)
    excerpts = await search._retrieve_documents(question(COOKING, 1), ALICE, None, 12, space_id=S1)

    assert {item["document_id"] for item in library} == {IN_S1}
    assert {item["payload"]["document_id"] for item in excerpts} == {IN_S1}
    assert len(await search._list_library(ALICE)) == 3
