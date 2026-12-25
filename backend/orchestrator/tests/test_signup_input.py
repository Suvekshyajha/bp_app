"""Sign-up with a name nobody can read, and two sign-ups with one address at once."""

import pytest

import models
import rate_limit
import routes
from auth import hash_password

ORIGIN = {"origin": "http://localhost:5173"}


@pytest.fixture(autouse=True)
def fresh_signups():
    rate_limit.signup_ip_limiter._events.clear()
    yield
    rate_limit.signup_ip_limiter._events.clear()


@pytest.fixture
def signup_client(app, client):
    app.include_router(routes.router, prefix="/api")
    return client


def signup(client, **changed):
    return client.post("/api/signup", headers=ORIGIN, json={
        "username": "alice", "email": "new@example.com", "password": "correct-horse-battery", **changed,
    })


def test_the_same_address_signed_up_twice_at_once_is_a_409(signup_client, session_factory, monkeypatch):
    def slow_hash(password):
        # The other request finishes while this one is hashing
        with session_factory() as other:
            other.add(models.User(id="other", username="first", email="new@example.com", password_hash="x"))
            other.commit()
        return hash_password(password)

    monkeypatch.setattr(routes, "hash_password", slow_hash)
    answer = signup(signup_client)

    assert answer.status_code == 409
    assert answer.json()["detail"] == "Email is already registered."


@pytest.mark.parametrize("name", ["   ", " a ", "\u200b\u200b\u200b", "\x00\x00", "\u200d\u200d", "\u3164\u3164", "a\x00"])
def test_a_name_nobody_can_read_is_refused(signup_client, db, name):
    answer = signup(signup_client, username=name)

    assert answer.status_code == 400
    assert isinstance(answer.json()["detail"], str)  # a sentence the form can show
    assert db.query(models.User).count() == 0


@pytest.mark.parametrize("name, saved", [("  Sita  Rai ", "Sita Rai"), ("bo\x00b", "bob"), ("सीता", "सीता"), ("क्\u200dष", "क्\u200dष")])
def test_a_name_is_saved_clean(signup_client, name, saved):
    answer = signup(signup_client, username=name)

    assert answer.status_code == 200
    assert answer.json()["username"] == saved
