"""Every route of the app, found from the app itself, so one that is added later is held to the same rules."""

import re
import uuid

import pytest
from fastapi.testclient import TestClient

import auth
import main
from conftest import login
from database import get_db

OPEN = {
    ("get", "/api/health"), ("get", "/api/signup-options"), ("post", "/api/signup"), ("post", "/api/login"),
    ("post", "/api/logout"), ("post", "/api/forgot-password"), ("post", "/api/reset-password"), ("post", "/api/verify-email"),
}
ROUTES = [(method, path) for path, methods in main.app.openapi()["paths"].items() for method in methods]


@pytest.fixture
def api(session_factory, monkeypatch):
    def override_get_db():
        with session_factory() as session:
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_db, override_get_db)

    return TestClient(main.app, headers={"Origin": auth.ALLOWED_ORIGINS[0]})


def ask(api, method, path):
    return api.request(method, re.sub(r"{.*?}", str(uuid.uuid4()), path), json={}).status_code


def test_the_routes_are_found():
    assert len(ROUTES) > 80 and OPEN <= set(ROUTES)


@pytest.mark.parametrize("method, path", sorted(set(ROUTES) - OPEN))
def test_it_needs_a_login(api, method, path):
    assert ask(api, method, path) == 401


@pytest.mark.parametrize("method, path", sorted(one for one in ROUTES if one[1].startswith("/api/admin")))
def test_an_administrators_route_does_not_show_itself_to_others(api, db, user, method, path):
    login(api, db, user)

    assert ask(api, method, path) == 404
