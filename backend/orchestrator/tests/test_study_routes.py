"""The study endpoints: the session's user only, records through `ask`, generation through the retriever."""

import grpc
import pytest

import chat_client
import records_client
import records_pb2
import study
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter

CARD_ID = "11111111-2222-3333-4444-555555555555"
DOC_ID = "99999999-2222-3333-4444-555555555555"
TODAY = "2026-12-24"


def stored_card(**more):
    return records_pb2.StudyCard(
        id=CARD_ID, document_id=DOC_ID, source_name="Notes.pdf", chunk_index=2, page=4, has_page=True,
        passage="The passage.", question="Q?", answer="A.", due_on=TODAY, interval_days=0, reps=0, lapses=0, **more)


class Seen(list):
    """The calls made, in order; `.state` lets a test make the fakes fail."""

    state: dict


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(study.router, prefix="/api")
    monkeypatch.setattr(study, "study_limiter", SlidingWindowRateLimiter(1000, 60))
    monkeypatch.setattr(study, "study_generate_limiter", SlidingWindowRateLimiter(1000, 3600))
    state = {"fail": None, "generate_error": None}
    seen = Seen()
    seen.state = state

    async def ask(method, message, user_id):
        seen.append((method, user_id, message))

        if state["fail"]:
            raise state["fail"]

        if method == "DueStudyCards":
            return records_pb2.StudyCardsResponse(cards=[stored_card()])
        if method == "ListStudyCards":
            return records_pb2.StudyCardsResponse(cards=[stored_card()])
        if method == "StudyCounts":
            return records_pb2.StudyCountsResponse(total=3, due=2, new=1, reviewed_today=1)
        if method == "ReviewStudyCard":
            return stored_card()
        if method == "DeleteStudyCard":
            return records_pb2.DeletedResponse(deleted=True)

        raise AssertionError(method)

    async def generate(user_id, document_id, count, today):
        seen.append(("generate", user_id, document_id, count, today))

        if state["generate_error"]:
            raise state["generate_error"]

        return {"saved": 2, "skipped": 1, "document_name": "Notes.pdf"}

    monkeypatch.setattr(records_client, "ask", ask, raising=False)
    monkeypatch.setattr(chat_client, "generate_study_cards", generate, raising=False)

    return seen


def test_every_study_route_needs_a_login(client, calls):
    assert client.get(f"/api/study/cards/due?today={TODAY}").status_code == 401
    assert client.get(f"/api/study/counts?today={TODAY}").status_code == 401
    assert client.post(f"/api/study/cards/{CARD_ID}/review", json={"grade": "good", "today": TODAY}).status_code == 401
    assert client.get(f"/api/study/documents/{DOC_ID}/cards").status_code == 401
    assert client.delete(f"/api/study/cards/{CARD_ID}").status_code == 401
    assert client.post(f"/api/study/documents/{DOC_ID}/generate", json={"count": 5, "today": TODAY}).status_code == 401
    assert calls == []


def test_due_cards_and_counts_come_back_in_the_pages_shape_for_the_session_user(logged_in, calls, user):
    reply = logged_in.get(f"/api/study/cards/due?today={TODAY}&limit=7")

    assert reply.status_code == 200
    body = reply.json()
    assert body["cards"] == [{
        "id": CARD_ID, "document_id": DOC_ID, "source_name": "Notes.pdf", "chunk_index": 2, "page": 4,
        "passage": "The passage.", "question": "Q?", "answer": "A.", "due_on": TODAY, "interval_days": 0,
        "reps": 0, "lapses": 0,
    }]
    assert body["counts"] == {"total": 3, "due": 2, "new": 1, "reviewed_today": 1}
    methods = [(m, u) for m, u, _ in calls]
    assert methods == [("DueStudyCards", user.id), ("StudyCounts", user.id)]
    assert calls[0][2].limit == 7 and calls[0][2].today == TODAY


def test_a_card_without_a_page_gives_null(logged_in, calls, monkeypatch):
    async def ask(method, message, user_id):
        return records_pb2.StudyCardsResponse(cards=[records_pb2.StudyCard(id=CARD_ID, question="Q?", answer="A.", passage="P", source_name="n", document_id=DOC_ID, due_on=TODAY)])

    monkeypatch.setattr(records_client, "ask", ask)

    assert logged_in.get(f"/api/study/documents/{DOC_ID}/cards").json()["cards"][0]["page"] is None


def test_the_user_is_the_sessions_whatever_the_body_says(logged_in, calls, user):
    logged_in.post(f"/api/study/cards/{CARD_ID}/review", json={"grade": "good", "today": TODAY, "user_id": "someone-else"})

    method, who, message = calls[0]
    assert (method, who) == ("ReviewStudyCard", user.id)
    assert (message.id, message.grade, message.today) == (CARD_ID, "good", TODAY)


@pytest.mark.parametrize("body", [
    {"grade": "great", "today": TODAY}, {"grade": "GOOD", "today": TODAY}, {"grade": "good"}, {"today": TODAY},
    {"grade": "good", "today": "yesterday"},
])
def test_a_bad_review_is_refused_before_records(logged_in, calls, body):
    assert logged_in.post(f"/api/study/cards/{CARD_ID}/review", json=body).status_code == 422
    assert calls == []


def test_ids_that_are_not_uuids_are_not_found_without_asking_anyone(logged_in, calls):
    assert logged_in.post("/api/study/cards/not-a-uuid/review", json={"grade": "good", "today": TODAY}).status_code == 404
    assert logged_in.delete("/api/study/cards/not-a-uuid").status_code == 404
    assert logged_in.get("/api/study/documents/not-a-uuid/cards").status_code == 404
    assert logged_in.post("/api/study/documents/not-a-uuid/generate", json={"count": 5, "today": TODAY}).status_code == 404
    assert calls == []


def test_records_saying_not_found_is_a_404_and_invalid_is_a_400(logged_in, calls):
    calls.state["fail"] = records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND, "Card not found.")
    assert logged_in.post(f"/api/study/cards/{CARD_ID}/review", json={"grade": "good", "today": TODAY}).status_code == 404

    calls.state["fail"] = records_client.RecordsRefused(grpc.StatusCode.INVALID_ARGUMENT, "Invalid day.")
    reply = logged_in.get(f"/api/study/counts?today={TODAY}")
    assert reply.status_code == 400 and reply.json()["detail"] == "Invalid day."


def test_records_being_down_is_a_plain_503(logged_in, calls):
    calls.state["fail"] = records_client.RecordsDown("unreachable")
    reply = logged_in.get(f"/api/study/cards/due?today={TODAY}")

    assert reply.status_code == 503 and "unavailable" in reply.json()["detail"].lower()


def test_delete_returns_204_and_a_missing_card_404(logged_in, calls):
    assert logged_in.delete(f"/api/study/cards/{CARD_ID}").status_code == 204


def test_generate_passes_the_session_user_and_the_count_and_returns_what_was_saved(logged_in, calls, user):
    reply = logged_in.post(f"/api/study/documents/{DOC_ID}/generate", json={"count": 8, "today": TODAY})

    assert reply.status_code == 200
    assert reply.json() == {"saved": 2, "skipped": 1, "document_name": "Notes.pdf"}
    assert calls == [("generate", user.id, DOC_ID, 8, TODAY)]


@pytest.mark.parametrize("count", [0, 21, -1])
def test_generate_count_must_be_1_to_20(logged_in, calls, count):
    assert logged_in.post(f"/api/study/documents/{DOC_ID}/generate", json={"count": count, "today": TODAY}).status_code == 422
    assert calls == []


@pytest.mark.parametrize("code,expected", [
    (grpc.StatusCode.NOT_FOUND, 404),
    (grpc.StatusCode.FAILED_PRECONDITION, 422),
    (grpc.StatusCode.INVALID_ARGUMENT, 400),
    (grpc.StatusCode.UNAVAILABLE, 503),
    (grpc.StatusCode.INTERNAL, 503),
])
def test_generation_failures_are_plain_http_errors(logged_in, calls, code, expected):
    calls.state["generate_error"] = ChatServiceError(code, "Could not make questions from this document.")
    reply = logged_in.post(f"/api/study/documents/{DOC_ID}/generate", json={"count": 5, "today": TODAY})

    assert reply.status_code == expected
    assert "Traceback" not in reply.text


def test_generating_too_often_is_a_429_with_retry_after(logged_in, calls, monkeypatch):
    monkeypatch.setattr(study, "study_generate_limiter", SlidingWindowRateLimiter(1, 3600))

    assert logged_in.post(f"/api/study/documents/{DOC_ID}/generate", json={"count": 5, "today": TODAY}).status_code == 200
    again = logged_in.post(f"/api/study/documents/{DOC_ID}/generate", json={"count": 5, "today": TODAY})

    assert again.status_code == 429 and "retry-after" in {k.lower() for k in again.headers}
    assert len([c for c in calls if c[0] == "generate"]) == 1


# ---- records_client.ask: the real function, with the wire call replaced ----

import asyncio


def _ask_with(monkeypatch, code, reply=b"", details=""):
    seen = []

    async def call(method, request_bytes, user_id):
        seen.append((method, user_id))

        return code, reply, details

    monkeypatch.setattr(records_client, "call", call)

    return seen, lambda: asyncio.run(records_client.ask(
        "StudyCounts", records_pb2.StudyCountsRequest(user_id="forged", today=TODAY), "real-user"))


def test_ask_parses_the_reply_into_the_methods_reply_type(monkeypatch):
    seen, run = _ask_with(monkeypatch, 0, records_pb2.StudyCountsResponse(total=4, due=1).SerializeToString())

    found = run()

    assert (found.total, found.due) == (4, 1) and seen == [("StudyCounts", "real-user")]


def test_ask_gives_a_refusal_with_its_status_and_text(monkeypatch):
    _, run = _ask_with(monkeypatch, grpc.StatusCode.NOT_FOUND.value[0], details="Card not found.")

    with pytest.raises(records_client.RecordsRefused) as error:
        run()

    assert error.value.code == grpc.StatusCode.NOT_FOUND and error.value.details == "Card not found."


@pytest.mark.parametrize("code", [grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED])
def test_ask_treats_an_unreachable_or_slow_service_as_down(monkeypatch, code):
    _, run = _ask_with(monkeypatch, code.value[0], details="unreachable")

    with pytest.raises(records_client.RecordsDown):
        run()
