"""The space endpoints and the check that a space is the user's: the session's user only, records through `ask`."""

import asyncio
import uuid
from types import SimpleNamespace

import grpc
import pytest
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError

import main
import records_client
import records_pb2
import spaces
from rate_limit import SlidingWindowRateLimiter

SPACE_ID = "11111111-2222-4333-8444-555555555555"


def refusal(code, details=""):
    return records_client.RecordsRefused(code, details)


@pytest.fixture
def signed_in(logged_in, user):
    return logged_in, user.id


@pytest.fixture
def calls(app, monkeypatch):
    """The records calls made, in order; `fail["with"]` makes the next ones fail."""

    app.include_router(spaces.router, prefix="/api")
    app.add_exception_handler(RequestValidationError, main.invalid_request)  # as in the real app
    monkeypatch.setattr(spaces, "spaces_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []
    fail = {}

    async def ask(method, message, user_id):
        seen.append((method, user_id, message))

        if "with" in fail:
            raise fail["with"]

        if method == "ListSpaces":
            return records_pb2.ListSpacesResponse(spaces=[records_pb2.Space(id=SPACE_ID, name="Trip")])
        if method == "DeleteSpace":
            return records_pb2.DeletedResponse(deleted=fail.get("deleted", True))
        if method in ("CreateSpace", "RenameSpace"):
            return records_pb2.Space(id=message.id, name=message.name)
        if method == "GetSpace":
            return records_pb2.Space(id=message.id, name="Trip")

        raise AssertionError(method)

    monkeypatch.setattr(records_client, "ask", ask)

    return SimpleNamespace(seen=seen, fail=fail)


def test_spaces_are_listed_for_the_session_user(signed_in, calls):
    client, user_id = signed_in

    assert client.get("/api/spaces").json() == {"spaces": [{"id": SPACE_ID, "name": "Trip"}]}
    assert [(method, user) for method, user, _ in calls.seen] == [("ListSpaces", user_id)]


def test_a_new_space_gets_an_id_from_the_server(signed_in, calls):
    client, user_id = signed_in
    reply = client.post("/api/spaces", json={"name": "Trip", "id": SPACE_ID, "user_id": "someone-else"})
    method, user, message = calls.seen[0]

    assert reply.status_code == 201
    assert (method, user, message.name) == ("CreateSpace", user_id, "Trip")
    assert reply.json() == {"id": message.id, "name": "Trip"}
    assert message.id != SPACE_ID and str(uuid.UUID(message.id)) == message.id


def test_a_space_is_renamed_and_deleted(signed_in, calls):
    client, user_id = signed_in

    assert client.patch(f"/api/spaces/{SPACE_ID}", json={"name": "Exams"}).json() == {"id": SPACE_ID, "name": "Exams"}
    assert client.delete(f"/api/spaces/{SPACE_ID}").status_code == 204
    assert [(m, u, r.id) for m, u, r in calls.seen] == [
        ("RenameSpace", user_id, SPACE_ID), ("GetSpace", user_id, SPACE_ID), ("DeleteSpace", user_id, SPACE_ID),
    ]

    calls.fail["deleted"] = False
    assert client.delete(f"/api/spaces/{SPACE_ID}").status_code == 404


@pytest.mark.parametrize("code, details, status", [
    (grpc.StatusCode.ALREADY_EXISTS, "You already have a space with that name.", 409),
    (grpc.StatusCode.RESOURCE_EXHAUSTED, "You can have at most 20 spaces.", 409),
    (grpc.StatusCode.INVALID_ARGUMENT, "A space needs a name of 1 to 40 characters.", 422),
    (grpc.StatusCode.NOT_FOUND, "Space not found.", 404),
])
def test_a_refusal_says_why(signed_in, calls, code, details, status):
    client, _ = signed_in
    calls.fail["with"] = refusal(code, details)

    for reply in (
        client.post("/api/spaces", json={"name": "Trip"}),
        client.patch(f"/api/spaces/{SPACE_ID}", json={"name": "Trip"}),
    ):
        assert (reply.status_code, reply.json()["detail"]) == (status, details)


def test_an_unexpected_refusal_or_no_service_is_503_without_details(signed_in, calls):
    client, _ = signed_in

    for error in (records_client.RecordsDown("breaker"), refusal(grpc.StatusCode.UNAUTHENTICATED, "bad token")):
        calls.fail["with"] = error

        for reply in (client.get("/api/spaces"), client.delete(f"/api/spaces/{SPACE_ID}")):
            assert (reply.status_code, reply.json()["detail"]) == (503, "Spaces are unavailable. Please try again.")


def test_what_is_not_an_id_or_a_name_never_reaches_records(signed_in, calls):
    client, _ = signed_in

    assert client.patch("/api/spaces/nope", json={"name": "Trip"}).status_code == 404
    assert client.delete("/api/spaces/nope").status_code == 404

    for body in ({}, {"name": None}, {"name": "x" * 201}):
        assert client.post("/api/spaces", json=body).status_code == 422

    # Half of a surrogate pair cannot be sent on as text
    broken = client.post("/api/spaces", content=b'{"name": "\\ud800"}', headers={"content-type": "application/json"})
    assert broken.status_code == 422
    assert calls.seen == []


def test_a_session_is_needed(client, calls):
    assert client.get("/api/spaces").status_code == 401
    assert client.post("/api/spaces", json={"name": "Trip"}).status_code == 401
    assert client.patch(f"/api/spaces/{SPACE_ID}", json={"name": "Trip"}).status_code == 401
    assert client.delete(f"/api/spaces/{SPACE_ID}").status_code == 401
    assert calls.seen == []


def test_there_is_a_limit_per_user(signed_in, calls, monkeypatch):
    client, _ = signed_in
    monkeypatch.setattr(spaces, "spaces_limiter", SlidingWindowRateLimiter(1, 60))

    assert client.get("/api/spaces").status_code == 200
    assert client.get("/api/spaces").status_code == 429


# ---- verified_space: what every other route asks before it passes a space on ----

USER = SimpleNamespace(id="u1")


def check(space_id):
    return asyncio.run(spaces.verified_space(space_id, USER))


def test_no_space_needs_no_check(calls):
    assert check(None) is None
    assert check("") is None
    assert calls.seen == []


def test_the_users_own_space_is_passed_on_in_its_stored_form(calls):
    assert check(SPACE_ID) == SPACE_ID
    assert check(SPACE_ID.replace("-", "").upper()) == SPACE_ID
    assert [(method, user) for method, user, _ in calls.seen] == [("GetSpace", "u1")] * 2


def test_an_unknown_space_is_404_and_no_service_is_503(calls):
    with pytest.raises(HTTPException) as bad:
        check("nope")

    assert (bad.value.status_code, bad.value.detail) == (404, "Space not found.")
    assert calls.seen == []

    for error, status in ((refusal(grpc.StatusCode.NOT_FOUND), 404), (records_client.RecordsDown("timeout"), 503)):
        calls.fail["with"] = error

        with pytest.raises(HTTPException) as raised:
            check(SPACE_ID)

        assert raised.value.status_code == status


def test_the_routes_are_part_of_the_app():
    assert "/api/spaces" in str(main.app.openapi()["paths"].keys())
