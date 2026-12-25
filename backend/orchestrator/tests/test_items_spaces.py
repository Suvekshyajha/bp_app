"""Lists and journal entries by space: the space is checked with records before the chat service hears of it,
and a move goes straight to records."""

import grpc
import pytest

import chat_client
import journal
import records as record_routes
import records_client
import records_pb2
import spaces
from rate_limit import SlidingWindowRateLimiter

ITEM = "11111111-1111-4111-8111-111111111111"
MISSING = "44444444-1111-4111-8111-111111111111"
MINE = "22222222-2222-4333-8444-555555555555"
THEIRS = "33333333-2222-4333-8444-555555555555"
ENTRY = {"title": "T", "content": "C", "entry_date": "2026-11-20"}
DAYS = "from=2026-11-01&to=2026-11-30"


@pytest.fixture
def asked(app, monkeypatch):
    """The calls records gets."""

    for module in (journal, record_routes, spaces):
        app.include_router(module.router, prefix="/api")
    for module, name in ((journal, "journal_limiter"), (journal, "journal_summary_limiter"),
                         (record_routes, "records_limiter"), (spaces, "spaces_limiter")):
        monkeypatch.setattr(module, name, SlidingWindowRateLimiter(1000, 60))

    calls = []

    async def ask(method, message, user_id):
        calls.append((method, user_id, message.id, getattr(message, "space_id", None)))
        space = message.id if method == "GetSpace" else message.space_id

        if space not in ("", MINE):
            raise records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND, "Space not found.")
        if message.id == MISSING:
            what = "List" if method == "MoveTrackerList" else "Entry"
            raise records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND, f"{what} not found.")

        return records_pb2.Space(id=MINE) if method == "GetSpace" else records_pb2.MoveToSpaceResponse()

    monkeypatch.setattr(records_client, "ask", ask)

    return calls


@pytest.fixture
def sent(asked, monkeypatch):
    """What the chat service is given: (call, user, the extra arguments)."""

    calls = []

    def fake(name, reply):
        async def call(user_id, *args, **more):
            calls.append((name, user_id, more))
            return reply

        monkeypatch.setattr(chat_client, name, call, raising=False)

    fake("list_journal", {"items": [], "total": 0, "matched": 0})
    fake("journal_days", [])
    fake("save_journal", {"id": ITEM, **ENTRY})
    fake("summarize_journal", {"text": "", "used": [], "matched": 0})
    fake("tracker_lists", [])
    fake("create_tracker_list", {"id": ITEM, "name": "Books"})

    return calls


def everything(client, space):
    return [
        client.get(f"/api/journal?space_id={space}"),
        client.get(f"/api/journal/days?{DAYS}&space_id={space}"),
        client.put(f"/api/journal/{ITEM}", json={**ENTRY, "space_id": space}),
        client.post("/api/journal/summary", json={"topic": "work", "space_id": space}),
        client.get(f"/api/records/lists?space_id={space}"),
        client.post("/api/records/lists", json={"name": "Books", "kind": "spending", "space_id": space}),
    ]


def test_the_users_space_is_passed_on(logged_in, user, sent):
    assert [reply.status_code for reply in everything(logged_in, MINE)] == [200, 200, 200, 200, 200, 201]
    assert [(who, more) for _, who, more in sent] == [(user.id, {"space_id": MINE})] * 6


def test_without_a_space_nothing_is_asked_or_sent(logged_in, sent, asked):
    assert all(reply.status_code in (200, 201) for reply in everything(logged_in, ""))
    assert [more for *_, more in sent] == [{}] * 6
    assert asked == []


@pytest.mark.parametrize("space", [THEIRS, "nope"])
def test_a_space_that_is_not_the_users_is_404_and_goes_no_further(logged_in, sent, space):
    for reply in everything(logged_in, space):
        assert (reply.status_code, reply.json()["detail"]) == (404, "Space not found.")

    assert sent == []


@pytest.mark.parametrize("path, method, missing", [
    ("/api/records/lists", "MoveTrackerList", "List not found."),
    ("/api/journal", "MoveJournalEntry", "Entry not found."),
])
def test_moving_an_item(logged_in, user, asked, path, method, missing):
    into = logged_in.put(f"{path}/{ITEM}/space", json={"space_id": MINE})
    out = logged_in.put(f"{path}/{ITEM}/space", json={"space_id": None})

    assert (into.status_code, into.json()) == (200, {"id": ITEM, "space_id": MINE})
    assert (out.status_code, out.json()) == (200, {"id": ITEM, "space_id": ""})
    assert asked == [(method, user.id, ITEM, MINE), (method, user.id, ITEM, "")]

    for item, space, reason in ((MISSING, MINE, missing), (ITEM, THEIRS, "Space not found."), (ITEM, "nope", "Space not found.")):
        reply = logged_in.put(f"{path}/{item}/space", json={"space_id": space})
        assert (reply.status_code, reply.json()["detail"]) == (404, reason)

    assert logged_in.put(f"{path}/{ITEM}/space", json={}).status_code == 422


def test_records_being_away_is_said_plainly(logged_in, asked, monkeypatch):
    async def down(*args):
        raise records_client.RecordsDown

    monkeypatch.setattr(records_client, "ask", down)

    for path in ("/api/records/lists", "/api/journal"):
        assert logged_in.put(f"{path}/{ITEM}/space", json={"space_id": MINE}).status_code == 503


def test_moving_needs_a_login(client, asked):
    for path in ("/api/records/lists", "/api/journal"):
        assert client.put(f"{path}/{ITEM}/space", json={"space_id": MINE}).status_code == 401

    assert asked == []
