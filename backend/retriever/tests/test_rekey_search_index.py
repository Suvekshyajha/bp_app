"""F-09: stored keyword vectors move to the keyed form, once, and a keyed
query then finds them (a real in-process Qdrant)."""

import pytest
from qdrant_client import QdrantClient, models

import rekey_search_index
from common.search_keys import keyed_sparse

NAME = "points"


@pytest.fixture
def store():
    client = QdrantClient(":memory:")
    client.create_collection(NAME, vectors_config={},
                             sparse_vectors_config={"sparse": models.SparseVectorParams()})
    client.upsert(NAME, points=[
        models.PointStruct(id=n, payload={"user_id": "u1"}, vector={
            "sparse": models.SparseVector(indices=[10 + n], values=[1.0])})
        for n in range(1, 4)
    ])
    return client


def indices(client):
    points, _ = client.scroll(NAME, limit=10, with_vectors=True, with_payload=True)
    return {p.id: list(p.vector["sparse"].indices) for p in points}, points


def test_old_points_are_rekeyed_once_and_match_a_keyed_query(store, monkeypatch):
    monkeypatch.setenv("SEARCH_HASH_KEY", "k" * 32)
    monkeypatch.setattr(rekey_search_index, "BATCH", 2)

    assert rekey_search_index.rekey(store, NAME) == 3
    first, points = indices(store)
    assert rekey_search_index.rekey(store, NAME) == 0  # safe to run twice
    assert indices(store)[0] == first
    assert all(p.payload == {"user_id": "u1", "sparse_keyed": True} for p in points)

    query = keyed_sparse({"indices": [12], "values": [1.0]})
    found = store.query_points(NAME, query=models.SparseVector(**query), using="sparse").points
    assert [p.id for p in found] == [2]
