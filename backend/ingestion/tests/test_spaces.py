"""Documents in spaces: the tag on the row and on its chunks, filtering, moving, and clearing a deleted space."""

import grpc
import pytest

import ingest_pb2
import jobs
import limits
import parsers
import qdrant_docs
import repository
from chunk_helpers import words
from database import engine, migrate_schema
from fakes import FakeQdrant
from grpc_api import OK, Api, metadata

Code = grpc.StatusCode
S1 = "11111111-2222-4333-8444-555555555555"
S2 = "22222222-2222-4333-8444-555555555555"


class SpaceQdrant(FakeQdrant):
    down = False

    def set_payload(self, *args, **kwargs):
        if self.down:
            raise ConnectionError("down")
        super().set_payload(*args, **kwargs)

    def delete_payload(self, *args, **kwargs):
        if self.down:
            raise ConnectionError("down")
        super().delete_payload(*args, **kwargs)


@pytest.fixture
def store(monkeypatch):
    fake = SpaceQdrant()
    monkeypatch.setattr(qdrant_docs, "client", fake)
    monkeypatch.setattr(limits, "ANALYSIS_ENABLED", False)
    monkeypatch.setattr(jobs, "parse_in_child", parsers.parse_file)
    monkeypatch.setattr(
        jobs, "_embed",
        lambda texts: [{"dense": [0.1] * 4, "sparse": {"indices": [1], "values": [1.0]}} for _ in texts],
    )
    return fake


@pytest.fixture
def api(session_factory, store):
    running = Api()
    yield running
    running.close()


def upload(api, space="", user="user-a", text="first"):
    content = (text + "\n\n" + "\n\n".join(words(120, f"p{i}_") for i in range(4))).encode()

    def pieces():
        yield ingest_pb2.UploadRequest(info=ingest_pb2.UploadInfo(filename="notes.txt", space_id=space))
        yield ingest_pb2.UploadRequest(chunk=content)

    return api.call("Upload", pieces(), metadata(user))


def run():
    jobs.process_document(repository.claim_next_job()["id"])


def add(api, space="", user="user-a", text="first"):
    """A finished document; its id."""

    result = upload(api, space, user, text)
    assert result.code == OK, result.detail
    run()

    return result.value.document.id


def listed(api, space="", user="user-a"):
    result = api.call("ListDocuments", ingest_pb2.ListDocumentsRequest(space_id=space), metadata(user))
    assert result.code == OK, result.detail

    return {document.id: document.space_id for document in result.value.documents}


def move(api, document_id, space, user="user-a"):
    return api.call("MoveDocument", ingest_pb2.MoveDocumentRequest(document_id=document_id, space_id=space), metadata(user))


def clear(api, space, user="user-a"):
    return api.call("ClearSpace", ingest_pb2.ClearSpaceRequest(space_id=space), metadata(user))


def tags(store, document_id):
    """The space of every chunk of a document: "-" for a chunk without the key."""

    found = [p["payload"] for p in store.points.values() if p["payload"]["document_id"] == document_id]
    assert found and {payload["status"] for payload in found} == {"ready"}

    return {payload.get("space_id", "-") for payload in found}


def test_an_upload_into_a_space_tags_the_row_and_every_chunk(api, store):
    document = add(api, S1)

    assert listed(api) == {document: S1}
    assert tags(store, document) == {S1}


def test_an_upload_without_a_space_has_no_tag(api, store):
    document = add(api)

    assert listed(api) == {document: ""}
    assert tags(store, document) == {"-"}


def test_a_list_holds_one_space_or_everything_and_only_the_users_own(api):
    one, two, none = add(api, S1, text="one"), add(api, S2, text="two"), add(api, text="none")
    theirs = add(api, S1, user="user-b", text="theirs")  # the same text as a tag

    assert set(listed(api, S1)) == {one}
    assert set(listed(api, S2)) == {two}
    assert set(listed(api)) == {one, two, none}
    assert set(listed(api, S1, user="user-b")) == {theirs}


def test_uploading_the_same_file_again_keeps_its_space(api, store):
    document = add(api, S1)
    again = upload(api, S2)

    assert (again.value.existing, again.value.document.space_id) == (True, S1)
    assert listed(api) == {document: S1}


def test_moving_changes_the_row_and_the_chunks(api, store):
    document, other = add(api, S1), add(api, S1, text="other")

    moved = move(api, document, S2)
    assert (moved.code, moved.value.space_id) == (OK, S2)
    assert (tags(store, document), tags(store, other)) == ({S2}, {S1})

    assert move(api, document, "").value.space_id == ""
    assert tags(store, document) == {"-"}
    assert listed(api) == {document: "", other: S1}


def test_another_users_document_is_not_found_and_not_moved(api, store):
    document = add(api, S1)

    assert move(api, document, S2, user="user-b").code == Code.NOT_FOUND
    assert move(api, "nothing", S2).code == Code.NOT_FOUND
    assert listed(api) == {document: S1} and tags(store, document) == {S1}


def test_a_move_that_could_not_reach_the_index_can_be_repeated(api, store):
    document = add(api, S1)
    store.down = True

    assert move(api, document, S2).code == Code.UNAVAILABLE
    assert listed(api) == {document: S2}  # the row is the truth

    store.down = False
    assert move(api, document, S2).code == OK
    assert tags(store, document) == {S2}


def test_a_move_while_the_document_is_processed_is_not_lost(api, store, monkeypatch):
    real = qdrant_docs.upsert_chunks
    document = upload(api, S1).value.document.id

    def moved_after_storing(*args, **kwargs):
        real(*args, **kwargs)
        assert move(api, document, S2).code == OK

    monkeypatch.setattr(qdrant_docs, "upsert_chunks", moved_after_storing)
    run()

    assert listed(api) == {document: S2}
    assert tags(store, document) == {S2}


def test_a_move_in_the_middle_of_tagging_wins(api, store, monkeypatch):
    """The worker has read S1; the user moves to S2 before the worker writes its tag."""

    real = store.set_payload
    document = upload(api, S1).value.document.id
    state = {"moved": False}

    def late(collection_name, payload, points, wait=False):
        if payload.get("space_id") == S1 and not state["moved"]:
            state["moved"] = True
            assert move(api, document, S2).code == OK
        real(collection_name=collection_name, payload=payload, points=points, wait=wait)

    monkeypatch.setattr(store, "set_payload", late)
    run()

    assert state["moved"]
    assert tags(store, document) == {S2}


def test_clearing_a_space_keeps_the_documents(api, store):
    one, two = add(api, S1, text="one"), add(api, S2, text="two")
    theirs = add(api, S1, user="user-b", text="theirs")

    assert clear(api, S1).code == OK
    assert clear(api, S1).code == OK  # safe to repeat

    assert listed(api) == {one: "", two: S2}
    assert (tags(store, one), tags(store, two), tags(store, theirs)) == ({"-"}, {S2}, {S1})
    assert listed(api, user="user-b") == {theirs: S1}


def test_a_clear_that_could_not_reach_the_index_is_finished_by_the_next(api, store):
    document = add(api, S1)
    store.down = True
    assert clear(api, S1).code == Code.UNAVAILABLE

    store.down = False
    assert clear(api, S1).code == OK
    assert tags(store, document) == {"-"}


def test_what_is_not_a_space_id_is_refused(api, store):
    document = add(api)

    for bad in ("nope", "x" * 5000):
        assert upload(api, bad, text="bad").code == Code.INVALID_ARGUMENT
        assert move(api, document, bad).code == Code.INVALID_ARGUMENT
        assert clear(api, bad).code == Code.INVALID_ARGUMENT
        assert api.call("ListDocuments", ingest_pb2.ListDocumentsRequest(space_id=bad), metadata()).code == Code.INVALID_ARGUMENT

    assert clear(api, "").code == Code.INVALID_ARGUMENT  # "no space" cannot be cleared
    assert listed(api) == {document: ""}


def test_an_older_database_gets_the_column_and_keeps_its_documents(api):
    document = add(api)

    with engine.begin() as db:
        db.exec_driver_sql("ALTER TABLE documents DROP COLUMN space_id")

    migrate_schema()
    migrate_schema()

    assert listed(api) == {document: ""}
    assert listed(api, S1) == {}


def test_an_existing_collection_gets_the_index_once(monkeypatch):
    from types import SimpleNamespace

    from common.settings import DENSE_DIM

    made = []
    schema = {"user_id": object()}
    info = SimpleNamespace(
        payload_schema=schema,
        config=SimpleNamespace(params=SimpleNamespace(vectors={"dense": SimpleNamespace(size=DENSE_DIM)})),
    )

    def create(collection_name, field_name, field_schema):
        made.append(field_name)
        schema[field_name] = object()

    monkeypatch.setattr(qdrant_docs, "client", SimpleNamespace(
        collection_exists=lambda name: True, get_collection=lambda name: info, create_payload_index=create,
    ))

    qdrant_docs.ensure_collection()
    qdrant_docs.ensure_collection()

    assert made.count("space_id") == 1 and "user_id" not in made
