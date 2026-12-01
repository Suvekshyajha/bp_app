"""Every refused request is logged once, by the handler in main.py.

Routes raise HTTPException without logging; the handler adds the status,
route, user and message, and the response stays what FastAPI sends.
"""

import logging

import pytest
from fastapi.testclient import TestClient

import main
import rate_limit
from database import get_db

ORIGIN = "http://localhost:5173"


@pytest.fixture
def api(session_factory):
    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    for limiter in ("signup_ip_limiter", "api_ip_limiter"):
        getattr(rate_limit, limiter)._events.clear()

    main.app.dependency_overrides[get_db] = override_get_db
    yield TestClient(main.app, base_url="https://testserver", headers={"Origin": ORIGIN})
    main.app.dependency_overrides.pop(get_db, None)


def refusals(caplog):
    return [r for r in caplog.records if "refused" in r.getMessage()]


def test_a_refused_request_keeps_its_response_and_logs_once(api, caplog):
    with caplog.at_level(logging.WARNING, logger="main"):
        response = api.get("/api/me")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not logged in."}

    [record] = refusals(caplog)
    assert record.getMessage() == (
        "GET /api/me refused: status=401 user=- detail=Not logged in."
    )


def test_the_log_names_the_logged_in_user_and_the_route_template(api, caplog):
    signed_up = api.post("/api/signup", json={
        "username": "alice", "email": "alice@example.com", "password": "long-password-1",
    })
    assert signed_up.status_code == 200
    user_id = api.get("/api/me").json()["user_id"]

    with caplog.at_level(logging.WARNING, logger="main"):
        response = api.get("/api/documents/not-a-real-id")

    assert response.status_code >= 400
    [record] = refusals(caplog)
    message = record.getMessage()
    assert f"user={user_id}" in message
    assert "/api/documents/{document_id}" in message
    assert "not-a-real-id" not in message


def test_a_successful_request_logs_no_refusal(api, caplog):
    with caplog.at_level(logging.WARNING, logger="main"):
        assert api.get("/api/health").status_code == 200

    assert refusals(caplog) == []
