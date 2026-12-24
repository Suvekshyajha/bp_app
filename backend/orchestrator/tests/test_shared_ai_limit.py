"""The app's shared daily limit also covers the other routes that ask the language model."""

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import rate_limit
from rate_limit import SlidingWindowRateLimiter

ORIGIN = {"origin": "http://localhost:5173"}
DOCUMENT = str(uuid.uuid4())

ROUTES = [
    ("/api/journal/summary", {"topic": "work"}),
    ("/api/study/generate", {"document_ids": [DOCUMENT], "count": 5, "today": "2026-12-24"}),
    ("/api/study/ask", {"question": "What is osmosis?", "document_ids": [DOCUMENT]}),
    ("/api/conversations/conv-12345678/continue", None),
]


@pytest.fixture
def api(logged_in, app):
    main.app.dependency_overrides.update(app.dependency_overrides)
    client = TestClient(main.app, cookies=dict(logged_in.cookies))
    yield client
    main.app.dependency_overrides.clear()


@pytest.mark.parametrize("path, body", ROUTES)
def test_it_is_refused_when_the_app_has_used_its_day(api, monkeypatch, path, body):
    shared = SlidingWindowRateLimiter(1, 86400)
    shared.allow("all")
    monkeypatch.setattr(rate_limit, "global_chat_limiter", shared)

    reply = api.post(path, json=body, headers=ORIGIN)

    assert reply.status_code == 429
    assert reply.json()["detail"] == "The app has reached today's AI limit. Please try again tomorrow."
    assert int(reply.headers["retry-after"]) > 0


def test_a_body_that_cannot_be_encoded_is_a_422_and_is_not_echoed(api):
    reply = api.post("/api/signup", headers={**ORIGIN, "content-type": "application/json"},
                     content=b'{"username":"carol","email":"c@example.com","password":"secret-\\ud800"}')

    assert reply.status_code == 422
    assert "secret" not in reply.text


@pytest.mark.parametrize("file", ["backend/orchestrator/Dockerfile", "backend/render/start.sh", "run-all.ps1"])
def test_every_way_to_start_limits_the_size_of_a_chat_message(file):
    text = (Path(__file__).resolve().parents[3] / file).read_text(encoding="utf-8")

    assert "--ws-max-size 65536" in text
