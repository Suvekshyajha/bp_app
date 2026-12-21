"""Using the app keeps the login: any signed-in request restarts the clock."""

import uuid
from datetime import timedelta

import auth
from models import User, UserSession


class Request:
    def __init__(self, token):
        self.cookies = {auth.SESSION_COOKIE_NAME: token}
        self.state = type("State", (), {})()
        self.url = type("Url", (), {"path": "/api/me"})()  # a real request always has one


def signed_in(db, minutes_left):
    user = User(id=str(uuid.uuid4()), username="n", email=f"{uuid.uuid4()}@x.test", password_hash="x")
    db.add(user)
    db.commit()
    token = auth.create_session(db, user.id)
    db.query(UserSession).update({"expires_at": auth._now() + timedelta(minutes=minutes_left)})
    db.commit()
    return token


def minutes_left(db):
    db.expire_all()
    return (db.query(UserSession).one().expires_at - auth._now()).total_seconds() / 60


def test_a_request_restarts_the_clock(db):
    token = signed_in(db, 2)

    auth.get_current_user(Request(token), db)

    assert minutes_left(db) > auth.SESSION_MINUTES - 0.5


def test_a_fresh_session_is_not_written_again(db):
    token = signed_in(db, auth.SESSION_MINUTES - 0.5)

    auth.get_current_user(Request(token), db)

    assert minutes_left(db) < auth.SESSION_MINUTES - 0.4
