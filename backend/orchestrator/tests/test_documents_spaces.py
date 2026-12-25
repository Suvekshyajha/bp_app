"""Documents by space: the space is checked with records before the ingestion service hears of it."""

import grpc
import pytest

import documents
import records_client
import records_pb2
import spaces
from conftest import ChatServiceError, IngestError
from rate_limit import SlidingWindowRateLimiter

DOC = "11111111-1111-4111-8111-111111111111"
MINE = "22222222-2222-4333-8444-555555555555"
THEIRS = "33333333-2222-4333-8444-555555555555"


@pytest.fixture(autouse=True)
def records(app, monkeypatch):
    """Records knows one space of the user's. `order` holds the calls to it, in order."""

    app.include_router(spaces.router, prefix="/api")
    monkeypatch.setattr(documents, "doc_upload_limiter", SlidingWindowRateLimiter(1000, 60))
    monkeypatch.setattr(spaces, "spaces_limiter", SlidingWindowRateLimiter(1000, 60))
    order = []

    async def ask(method, message, user_id):
        order.append((method, user_id, message.id))

        if message.id != MINE:
            raise records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND, "Space not found.")

        return records_pb2.DeletedResponse(deleted=True) if method == "DeleteSpace" else records_pb2.Space(id=MINE)

    monkeypatch.setattr(records_client, "ask", ask)

    return order


def upload(client, query=""):
    return client.post("/api/documents" + query, files={"file": ("notes.txt", b"hello", "text/plain")})


def test_upload_list_and_move_pass_on_the_users_space(logged_in, user, fake_ingest):
    assert upload(logged_in, f"?space_id={MINE}").status_code == 202
    assert logged_in.get(f"/api/documents?space_id={MINE}").status_code == 200
    moved = logged_in.put(f"/api/documents/{DOC}/space", json={"space_id": MINE})

    assert (moved.status_code, moved.json()["space_id"]) == (200, MINE)
    assert fake_ingest.spaces == [("upload", MINE), ("list", MINE), ("move", MINE)]
    assert {call[1] for call in fake_ingest.calls} == {user.id}


def test_without_a_space_nothing_is_asked_or_sent(logged_in, fake_ingest, records):
    assert upload(logged_in).status_code == 202
    assert logged_in.get("/api/documents").status_code == 200
    assert logged_in.get("/api/documents?space_id=").status_code == 200

    assert fake_ingest.spaces == [("upload", ""), ("list", ""), ("list", "")]
    assert records == []


@pytest.mark.parametrize("space", [THEIRS, "nope"])
def test_a_space_that_is_not_the_users_is_404_and_ingestion_is_not_called(logged_in, fake_ingest, space):
    for reply in (
        upload(logged_in, f"?space_id={space}"),
        logged_in.get(f"/api/documents?space_id={space}"),
        logged_in.put(f"/api/documents/{DOC}/space", json={"space_id": space}),
    ):
        assert (reply.status_code, reply.json()["detail"]) == (404, "Space not found.")

    assert fake_ingest.calls == []


def test_null_takes_a_document_out_and_a_missing_field_does_not(logged_in, fake_ingest):
    assert logged_in.put(f"/api/documents/{DOC}/space", json={"space_id": None}).status_code == 200
    assert fake_ingest.spaces == [("move", "")]

    assert logged_in.put(f"/api/documents/{DOC}/space", json={}).status_code == 422
    assert logged_in.put("/api/documents/nope/space", json={"space_id": None}).status_code == 404
    assert fake_ingest.spaces == [("move", "")]


def test_a_move_reports_a_missing_document_or_service(logged_in, fake_ingest):
    for status in (404, 503):
        fake_ingest.error = IngestError(status, "Document not found.")
        assert logged_in.put(f"/api/documents/{DOC}/space", json={"space_id": None}).status_code == status


def test_moving_needs_a_session(client, fake_ingest):
    assert client.put(f"/api/documents/{DOC}/space", json={"space_id": None}).status_code == 401
    assert fake_ingest.calls == []


def test_deleting_a_space_first_takes_its_documents_and_chats_out(logged_in, user, fake_ingest, fake_service, records):
    assert logged_in.delete(f"/api/spaces/{MINE}").status_code == 204

    assert fake_ingest.calls == fake_service.calls == [("clear_space", user.id, MINE)]
    assert [method for method, *_ in records] == ["GetSpace", "DeleteSpace"]


def test_a_space_stays_when_its_documents_could_not_be_taken_out(logged_in, fake_ingest, records):
    fake_ingest.error = IngestError(503)
    reply = logged_in.delete(f"/api/spaces/{MINE}")

    assert (reply.status_code, reply.json()["detail"]) == (503, "Spaces are unavailable. Please try again.")
    assert "DeleteSpace" not in [method for method, *_ in records]


def test_a_space_stays_when_its_chats_could_not_be_taken_out(logged_in, fake_service, records):
    fake_service.error = ChatServiceError(grpc.StatusCode.UNAVAILABLE)
    reply = logged_in.delete(f"/api/spaces/{MINE}")

    assert (reply.status_code, reply.json()["detail"]) == (503, "Spaces are unavailable. Please try again.")
    assert "DeleteSpace" not in [method for method, *_ in records]


def test_another_users_space_is_not_cleared(logged_in, fake_ingest, fake_service):
    assert logged_in.delete(f"/api/spaces/{THEIRS}").status_code == 404
    assert fake_ingest.calls == fake_service.calls == []
