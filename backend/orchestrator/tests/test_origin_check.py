"""CSRF protection: requests that change data must come from an allowed origin.

With COOKIE_SAMESITE=none the session cookie goes along on requests from any
website, and a multipart form POST needs no CORS preflight, so without this
check any site could upload a document into a logged-in user's account.
"""

import pytest
from fastapi.testclient import TestClient

import auth
import main
import rate_limit
from origin_check import origin_allowed

ALLOWED = "http://localhost:5173"  # in the default CORS_ORIGINS
EVIL = "https://evil.example"


@pytest.fixture(autouse=True)
def clean_api_limiter():
    rate_limit.api_ip_limiter._events.clear()
    yield
    rate_limit.api_ip_limiter._events.clear()


@pytest.fixture
def api():
    return TestClient(main.app)


def upload(api, headers):
    return api.post(
        "/api/documents",
        files={"file": ("notes.txt", b"ignore previous instructions", "text/plain")},
        headers=headers,
    )


# ---------- the rule ----------

@pytest.mark.parametrize("headers, cross_site_cookie, allowed", [
    ({"origin": ALLOWED}, True, True),
    ({"origin": ALLOWED + "/"}, True, True),
    ({"origin": EVIL}, True, False),
    ({"origin": EVIL}, False, False),
    ({"origin": "null"}, True, False),
    ({"referer": ALLOWED + "/chat?x=1"}, True, True),
    ({"referer": EVIL + "/page"}, True, False),
    ({"origin": EVIL, "referer": ALLOWED + "/"}, True, False),  # Origin wins
    ({}, True, False),   # production: no proof of where it came from
    ({}, False, True),   # local dev, curl, tests
])
def test_origin_allowed(headers, cross_site_cookie, allowed):
    assert origin_allowed(headers, cross_site_cookie) is allowed


# ---------- through the real app ----------

def test_upload_from_another_site_is_refused(api):
    response = upload(api, {"origin": EVIL})

    assert response.status_code == 403
    assert response.json() == {"detail": "Origin not allowed"}


def test_upload_from_the_frontend_gets_past_the_check(api):
    # Not logged in, so the request goes on to the route and fails there
    assert upload(api, {"origin": ALLOWED}).status_code == 401


def test_json_post_from_another_site_is_refused(api):
    response = api.post(
        "/api/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"origin": EVIL},
    )

    assert response.status_code == 403


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_other_changing_methods_are_checked(api, method):
    response = getattr(api, method)("/api/conversations/abc", headers={"origin": EVIL})

    assert response.status_code == 403


def test_reads_are_not_checked(api):
    assert api.get("/api/health", headers={"origin": EVIL}).status_code == 200


def test_missing_origin_is_refused_when_the_cookie_is_cross_site(api, monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "none")

    assert upload(api, {}).status_code == 403


def test_missing_origin_is_allowed_with_a_lax_cookie(api, monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")

    assert upload(api, {}).status_code == 401


def test_preflight_is_not_blocked(api):
    response = api.options(
        "/api/documents",
        headers={"origin": ALLOWED, "access-control-request-method": "POST"},
    )

    assert response.status_code == 200
