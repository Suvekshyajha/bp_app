"""The facts endpoints check the login and pass on to the chat service."""

import grpc
import pytest

import chat_client
from conftest import ChatServiceError

FACT_ID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def calls(monkeypatch):
    seen = []

    async def list_facts(user_id):
        seen.append(("list", user_id))
        return {"items": [{"id": FACT_ID, "content": "Likes tea"}], "proposals": []}

    async def resolve_fact_proposal(user_id, thread_id, decisions):
        seen.append(("resolve", user_id, thread_id, decisions))
        if thread_id != FACT_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")
        return {"remembered": ["Likes tea"], "journaled": 0}

    async def create_fact(user_id, content):
        seen.append(("create", user_id, content))
        return {"id": FACT_ID, "content": content}

    async def update_fact(user_id, fact_id, content):
        seen.append(("update", user_id, fact_id, content))
        if fact_id != FACT_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")
        return {"id": fact_id, "content": content}

    async def delete_facts(user_id, fact_ids):
        seen.append(("delete", user_id, fact_ids))
        return [FACT_ID] if fact_ids is None or FACT_ID in fact_ids else []

    for name, fn in locals().copy().items():
        if name in ("list_facts", "create_fact", "update_fact", "delete_facts", "resolve_fact_proposal"):
            monkeypatch.setattr(chat_client, name, fn, raising=False)

    return seen


def test_facts_require_login(client):
    assert client.get("/api/facts").status_code == 401
    assert client.delete("/api/facts").status_code == 401


def test_list_uses_the_logged_in_user(logged_in, user, calls):
    assert logged_in.get("/api/facts").json() == {
        "items": [{"id": FACT_ID, "content": "Likes tea"}], "proposals": []
    }
    assert calls == [("list", user.id)]


def test_create_and_validate(logged_in, user, calls):
    assert logged_in.post("/api/facts", json={"content": "Likes tea"}).status_code == 201
    assert logged_in.post("/api/facts", json={"content": ""}).status_code == 422
    assert logged_in.post("/api/facts", json={"content": "x" * 301}).status_code == 422
    assert calls == [("create", user.id, "Likes tea")]


def test_update_unknown_fact_is_404(logged_in, calls):
    other = "99999999-2222-3333-4444-555555555555"
    assert logged_in.put(f"/api/facts/{other}", json={"content": "a"}).status_code == 404
    assert logged_in.put("/api/facts/not-a-uuid", json={"content": "a"}).status_code == 404


def test_delete_one_and_all(logged_in, user, calls):
    assert logged_in.delete(f"/api/facts/{FACT_ID}").status_code == 204
    assert logged_in.delete("/api/facts/99999999-2222-3333-4444-555555555555").status_code == 404
    assert logged_in.delete("/api/facts").status_code == 204
    assert calls[-1] == ("delete", user.id, None)


def test_resolve_passes_the_decisions_on(logged_in, user, calls):
    body = {"decisions": [{"index": 0, "approve": True, "text": "Likes green tea"}]}

    response = logged_in.post(f"/api/facts/proposals/{FACT_ID}", json=body)

    assert response.json() == {"remembered": ["Likes tea"], "journaled": 0}
    assert calls[-1] == (
        "resolve", user.id, FACT_ID,
        [{"index": 0, "approve": True, "text": "Likes green tea", "title": None, "date": None,
          "amount": None, "unit": None, "category": None, "list_id": None}],
    )


def test_resolve_passes_a_journal_title_and_date_on(logged_in, user, calls):
    body = {"decisions": [{"index": 1, "approve": True, "title": "Big day", "date": "2026-12-03"}]}

    assert logged_in.post(f"/api/facts/proposals/{FACT_ID}", json=body).status_code == 200
    assert calls[-1][3] == [{"index": 1, "approve": True, "text": None, "title": "Big day", "date": "2026-12-03",
                             "amount": None, "unit": None, "category": None, "list_id": None}]


def test_resolve_refuses_a_date_that_is_not_a_date(logged_in, calls):
    body = {"decisions": [{"index": 0, "approve": True, "date": "yesterday"}]}

    assert logged_in.post(f"/api/facts/proposals/{FACT_ID}", json=body).status_code == 422


def test_resolve_unknown_or_bad_id_is_404(logged_in, calls):
    body = {"decisions": []}
    other = "99999999-2222-3333-4444-555555555555"

    assert logged_in.post(f"/api/facts/proposals/{other}", json=body).status_code == 404
    assert logged_in.post("/api/facts/proposals/nope", json=body).status_code == 404


def test_resolve_requires_login(client):
    assert client.post(f"/api/facts/proposals/{FACT_ID}", json={"decisions": []}).status_code == 401
