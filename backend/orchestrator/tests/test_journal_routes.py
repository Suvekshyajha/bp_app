"""The journal endpoints check the login and pass on to the chat service."""

import grpc
import pytest

import chat_client
import journal
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter

ENTRY_ID = "11111111-2222-3333-4444-555555555555"
OTHER_ID = "99999999-2222-3333-4444-555555555555"
ENTRY = {"title": "Proposal", "content": "Done.", "entry_date": "2026-11-20"}


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(journal.router, prefix="/api")
    monkeypatch.setattr(journal, "journal_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []

    def missing(entry_id):
        if entry_id != ENTRY_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")

    async def list_journal(user_id, query, date_from, date_to, limit, topic=False):
        seen.append(("list", user_id, query, date_from, date_to, limit) + (("topic",) if topic else ()))
        return {"items": [], "total": 0, "matched": 0}

    async def get_journal(user_id, entry_id):
        missing(entry_id)
        return {"id": entry_id, **ENTRY}

    async def save_journal(user_id, entry_id, title, content, entry_date):
        seen.append(("save", user_id, entry_id, title, content, entry_date))
        missing(entry_id)
        return {"id": entry_id, **ENTRY}

    async def delete_journal(user_id, entry_id):
        seen.append(("delete", user_id, entry_id))
        missing(entry_id)

    for name, fn in (("list_journal", list_journal), ("get_journal", get_journal),
                     ("save_journal", save_journal), ("delete_journal", delete_journal)):
        monkeypatch.setattr(chat_client, name, fn, raising=False)

    return seen


def test_the_journal_requires_a_login(client, calls):
    assert client.get("/api/journal").status_code == 401
    assert client.put(f"/api/journal/{ENTRY_ID}", json=ENTRY).status_code == 401
    assert client.delete(f"/api/journal/{ENTRY_ID}").status_code == 401
    assert calls == []


def test_listing_passes_the_session_user_and_filters(logged_in, calls, user):
    reply = logged_in.get("/api/journal?q=tea&from=2026-11-01&to=2026-11-30&limit=5")

    assert reply.status_code == 200
    assert calls == [("list", user.id, "tea", "2026-11-01", "2026-11-30", 5)]


def test_saving_passes_the_entry_on(logged_in, calls, user):
    reply = logged_in.put(f"/api/journal/{ENTRY_ID}", json=ENTRY)

    assert reply.status_code == 200
    assert calls == [("save", user.id, ENTRY_ID, "Proposal", "Done.", "2026-11-20")]


@pytest.mark.parametrize("change", [
    {"entry_date": "yesterday"}, {"title": "t" * 201}, {"content": "c" * 10_001},
])
def test_a_bad_entry_is_refused_before_the_service(logged_in, calls, change):
    assert logged_in.put(f"/api/journal/{ENTRY_ID}", json={**ENTRY, **change}).status_code == 422
    assert calls == []


def test_unknown_foreign_and_malformed_ids_are_all_not_found(logged_in, calls):
    assert logged_in.get(f"/api/journal/{OTHER_ID}").status_code == 404
    assert logged_in.delete(f"/api/journal/{OTHER_ID}").status_code == 404
    assert logged_in.get("/api/journal/not-an-id").status_code == 404


def test_delete_answers_no_content(logged_in, calls):
    assert logged_in.delete(f"/api/journal/{ENTRY_ID}").status_code == 204


def test_the_journal_is_rate_limited(logged_in, calls, monkeypatch):
    monkeypatch.setattr(journal, "journal_limiter", SlidingWindowRateLimiter(1, 60))

    assert logged_in.get("/api/journal").status_code == 200
    assert logged_in.get("/api/journal").status_code == 429


@pytest.mark.parametrize("value,expected", [
    ("Asia/Kathmandu", "Asia/Kathmandu"),
    ("America/Argentina/Buenos_Aires", "America/Argentina/Buenos_Aires"),
    ("UTC", "UTC"),
    ("../../etc/passwd", ""),
    ("Asia/Kathmandu; DROP", ""),
    ("x" * 65, ""),
    (42, ""),
    (None, ""),
])
def test_only_a_zone_name_is_passed_on_from_the_browser(value, expected):
    import websocket

    assert websocket._time_zone(value) == expected


def test_topic_mode_is_passed_on_and_has_its_own_limit(logged_in, calls, user, monkeypatch):
    monkeypatch.setattr(journal, "memory_search_limiter", SlidingWindowRateLimiter(1, 60))

    assert logged_in.get("/api/journal?q=work&mode=topic").status_code == 200
    assert calls[-1] == ("list", user.id, "work", "", "", 5, "topic")
    assert logged_in.get("/api/journal?q=work&mode=topic").status_code == 429
    assert logged_in.get("/api/journal?q=work").status_code == 200


def test_an_unknown_search_mode_is_refused(logged_in, calls):
    assert logged_in.get("/api/journal?q=work&mode=magic").status_code == 422
