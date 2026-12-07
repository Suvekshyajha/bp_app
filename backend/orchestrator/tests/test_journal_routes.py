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


# ---------- Summaries ----------

@pytest.fixture
def summaries(calls, monkeypatch):
    monkeypatch.setattr(journal, "journal_summary_limiter", SlidingWindowRateLimiter(1000, 60))
    asked = []

    async def summarize_journal(user_id, entry_id="", date_from="", date_to="", topic=""):
        asked.append((user_id, entry_id, date_from, date_to, topic))
        if entry_id and entry_id != ENTRY_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")
        return {"text": "You finished it [J1].", "used": [
            {"id": ENTRY_ID, "title": "Proposal", "entry_date": "2026-11-20"}], "matched": 1}

    monkeypatch.setattr(chat_client, "summarize_journal", summarize_journal, raising=False)
    return asked


def test_a_summary_requires_a_login(client, summaries):
    assert client.post("/api/journal/summary", json={"date_from": "2026-11-01"}).status_code == 401
    assert summaries == []


def test_a_summary_passes_the_session_user_and_what_to_summarize(logged_in, summaries, user):
    reply = logged_in.post("/api/journal/summary", json={
        "date_from": "2026-11-01", "date_to": "2026-11-30", "topic": "  work   trip "})

    assert reply.status_code == 200
    assert reply.json()["text"] == "You finished it [J1]."
    assert reply.json()["used"][0]["title"] == "Proposal"
    assert summaries == [(user.id, "", "2026-11-01", "2026-11-30", "work trip")]


def test_one_entry_can_be_summarized_and_its_id_is_checked(logged_in, summaries, user):
    assert logged_in.post("/api/journal/summary", json={"entry_id": ENTRY_ID}).status_code == 200
    assert summaries[-1] == (user.id, ENTRY_ID, "", "", "")
    assert logged_in.post("/api/journal/summary", json={"entry_id": "not-an-id"}).status_code == 404
    assert logged_in.post("/api/journal/summary", json={"entry_id": OTHER_ID}).status_code == 404


def test_nothing_to_summarize_is_refused_before_the_service(logged_in, summaries):
    assert logged_in.post("/api/journal/summary", json={}).status_code == 400
    assert logged_in.post("/api/journal/summary", json={"topic": "   "}).status_code == 400
    assert logged_in.post("/api/journal/summary", json={"date_from": "soon"}).status_code == 422
    assert logged_in.post("/api/journal/summary", json={"topic": "t" * 101}).status_code == 422
    assert summaries == []


def test_summaries_have_their_own_tight_limit(logged_in, summaries, monkeypatch):
    monkeypatch.setattr(journal, "journal_summary_limiter", SlidingWindowRateLimiter(1, 60))
    body = {"date_from": "2026-11-01"}

    assert logged_in.post("/api/journal/summary", json=body).status_code == 200
    assert logged_in.post("/api/journal/summary", json=body).status_code == 429
    assert len(summaries) == 1


def test_a_summary_that_cannot_be_written_is_a_503(logged_in, summaries, monkeypatch):
    async def down(*args, **kwargs):
        raise ChatServiceError(grpc.StatusCode.UNAVAILABLE, "x")

    monkeypatch.setattr(chat_client, "summarize_journal", down, raising=False)

    assert logged_in.post("/api/journal/summary", json={"date_from": "2026-11-01"}).status_code == 503


# ---------- Mood, tags and days ----------

def test_the_mood_and_tags_reach_the_service(logged_in, calls, monkeypatch, user):
    seen = {}

    async def save_journal(user_id, entry_id, title, content, entry_date, mood=0, tags=None):
        seen.update(mood=mood, tags=tags)
        return {"id": entry_id, "title": title, "content": content, "entry_date": entry_date, "mood": mood, "tags": tags}

    monkeypatch.setattr(chat_client, "save_journal", save_journal, raising=False)

    reply = logged_in.put(f"/api/journal/{ENTRY_ID}", json={**ENTRY, "mood": 4, "tags": ["work"]})

    assert reply.status_code == 200 and seen == {"mood": 4, "tags": ["work"]}


@pytest.mark.parametrize("change", [
    {"mood": 0}, {"mood": 6}, {"tags": ["a"] * 6}, {"tags": ["x" * 31]}, {"tags": "work"},
])
def test_a_bad_mood_or_tags_are_refused_before_the_service(logged_in, calls, change):
    assert logged_in.put(f"/api/journal/{ENTRY_ID}", json={**ENTRY, **change}).status_code == 422
    assert calls == []


def test_the_list_can_be_filtered_by_mood_and_tag(logged_in, calls, monkeypatch, user):
    seen = []

    async def list_journal(user_id, query, date_from, date_to, limit, topic=False, mood=0, tag=""):
        seen.append((mood, tag))
        return {"items": [], "total": 0, "matched": 0}

    monkeypatch.setattr(chat_client, "list_journal", list_journal, raising=False)

    assert logged_in.get("/api/journal?mood=4&tag=work").status_code == 200
    assert logged_in.get("/api/journal").status_code == 200
    assert seen == [(4, "work"), (0, "")]
    assert logged_in.get("/api/journal?mood=9").status_code == 422
    assert logged_in.get("/api/journal?tag=" + "x" * 31).status_code == 422


@pytest.fixture
def days_calls(calls, monkeypatch):
    seen = []

    async def journal_days(user_id, date_from, date_to):
        seen.append((user_id, date_from, date_to))
        return [{"date": "2026-11-20", "count": 2, "mood": 3.5}]

    monkeypatch.setattr(chat_client, "journal_days", journal_days, raising=False)
    return seen


def test_days_need_a_login(client, days_calls):
    assert client.get("/api/journal/days?from=2026-11-01&to=2026-11-30").status_code == 401
    assert days_calls == []


def test_days_pass_the_session_user_and_the_stretch(logged_in, days_calls, user):
    reply = logged_in.get("/api/journal/days?from=2026-11-01&to=2026-11-30")

    assert reply.status_code == 200
    assert reply.json() == {"days": [{"date": "2026-11-20", "count": 2, "mood": 3.5}]}
    assert days_calls == [(user.id, "2026-11-01", "2026-11-30")]


@pytest.mark.parametrize("query", [
    "from=2026-11-30&to=2026-11-01", "from=2020-01-01&to=2026-11-01", "from=2026-11-01", "from=x&to=y",
])
def test_a_bad_stretch_of_days_is_refused(logged_in, days_calls, query):
    assert logged_in.get("/api/journal/days?" + query).status_code in (400, 422)
    assert days_calls == []
