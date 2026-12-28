"""Deleting an account: the documents, their chunks and files of one user go, and nobody else's."""

import grpc
import pytest

import file_store
import ingest_pb2
import limits
import qdrant_docs
import repository
from fakes import FakeQdrant
from grpc_api import OK, Api, metadata


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("KEEP_ORIGINALS", "true")
    monkeypatch.setenv("ORIGINALS_DIR", str(tmp_path))
    fake = FakeQdrant()
    monkeypatch.setattr(qdrant_docs, "client", fake)
    return fake


@pytest.fixture
def api(session_factory, store):
    running = Api()
    yield running
    running.close()


def erase(api, user):
    return api.call("EraseUser", ingest_pb2.EraseUserRequest(), metadata(user=user)).code


def test_only_the_users_documents_and_files_go(api, monkeypatch):
    mine = [api.upload(content=text, user="alice").value.document.id for text in (b"one", b"two")]
    other = api.upload(content=b"three", user="bob").value.document.id
    file_store._folder_path("alice", "left-by-a-crash").write_bytes(b"x")  # no row knows it
    erased = []
    monkeypatch.setattr(qdrant_docs, "delete_user", erased.append)

    assert erase(api, "alice") == OK and erase(api, "alice") == OK

    assert erased == ["alice", "alice"]
    assert repository.list_documents("alice") == [] and len(repository.list_documents("bob")) == 1
    assert not any((limits.UPLOAD_DIR / one).exists() for one in mine) and (limits.UPLOAD_DIR / other).exists()
    assert not file_store._folder_path("alice", "x").parent.exists() and file_store._folder_path("bob", other).exists()


def test_when_the_index_is_down_everything_stays_for_the_next_try(api, monkeypatch):
    one = api.upload(user="alice").value.document.id

    def down(user):
        raise ConnectionError

    monkeypatch.setattr(qdrant_docs, "delete_user", down)

    assert erase(api, "alice") == grpc.StatusCode.UNAVAILABLE
    assert len(repository.list_documents("alice")) == 1 and file_store._folder_path("alice", one).exists()


def test_the_chunks_are_chosen_by_the_user_alone():
    from qdrant_client import QdrantClient, models

    local = QdrantClient(":memory:")
    local.create_collection(qdrant_docs.COLLECTION_NAME, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    local.upsert(qdrant_docs.COLLECTION_NAME, [
        models.PointStruct(id=n, vector=[1.0, 0.0], payload={"user_id": user}) for n, user in enumerate(("alice", "bob", "alice"))
    ])
    real, qdrant_docs.client = qdrant_docs.client, local
    try:
        qdrant_docs.delete_user("alice")
        assert [point.payload["user_id"] for point in local.scroll(qdrant_docs.COLLECTION_NAME)[0]] == ["bob"]
    finally:
        qdrant_docs.client = real
        local.close()


def test_every_file_in_the_bucket_under_the_user_goes(monkeypatch):
    class Bucket:
        def __init__(self):
            self.keys = [file_store._key("alice", str(n)) for n in range(3)] + [file_store._key("bob", "0")]

        def list_objects_v2(self, Bucket, Prefix):
            return {"Contents": [{"Key": key} for key in self.keys if key.startswith(Prefix)][:2]}  # two a page

        def delete_object(self, Bucket, Key):
            self.keys.remove(Key)

    bucket = Bucket()
    monkeypatch.setenv("STORAGE_BUCKET", "b")
    monkeypatch.setattr(file_store, "_client", bucket)

    file_store.delete_user("alice")

    assert bucket.keys == [file_store._key("bob", "0")]
