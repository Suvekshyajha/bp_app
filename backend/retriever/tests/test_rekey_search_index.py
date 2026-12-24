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


@pytest.mark.parametrize("vector", [{}, {"sparse": models.SparseVector(indices=[], values=[])}])
def test_a_point_with_no_keywords_is_only_marked(monkeypatch, vector):
    """Real Qdrant refuses an update with an empty vector (422), which the in-process one accepts."""

    class Client:
        def __init__(self):
            self.updated, self.marked = [], []

        def scroll(self, **_):
            words = {"sparse": models.SparseVector(indices=[11], values=[1.0])}
            return [models.Record(id=1, payload={}, vector=words), models.Record(id=2, payload={}, vector=vector)], None

        def update_vectors(self, points, **_):
            assert points and all(p.vector["sparse"].indices for p in points)
            self.updated += [p.id for p in points]

        def set_payload(self, points, **_):
            self.marked += points

    monkeypatch.setenv("SEARCH_HASH_KEY", "k" * 32)
    client = Client()

    assert rekey_search_index.rekey(client, NAME) == 2
    assert client.updated == [1]
    assert client.marked == [1, 2]
