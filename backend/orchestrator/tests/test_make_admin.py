"""make_admin.py: the only way to make an account an administrator."""

import uuid

import pytest

import make_admin
import models

EMAIL = "boss@example.com"


@pytest.fixture
def db(session_factory, monkeypatch):
    monkeypatch.setattr(make_admin, "SessionLocal", session_factory)
    monkeypatch.setattr(make_admin, "create_tables", lambda: None)
    session = session_factory()
    session.add(models.User(id=str(uuid.uuid4()), username="n", email=EMAIL, password_hash="h"))
    session.commit()
    yield session
    session.close()


def admins(db):
    db.expire_all()
    return db.query(models.AdminUser).count()


def test_it_grants_once_however_often_it_runs(db):
    assert make_admin.main([EMAIL]) == 0
    assert make_admin.main([EMAIL]) == 0
    assert admins(db) == 1


def test_capitals_and_spaces_in_the_address_are_ignored(db):
    assert make_admin.main([f"  {EMAIL.upper()} "]) == 0
    assert admins(db) == 1


def test_an_unknown_address_fails_and_creates_nothing(db, capsys):
    assert make_admin.main(["nobody@example.com"]) == 1
    assert admins(db) == 0
    assert db.query(models.User).count() == 1
    assert "Sign up" in capsys.readouterr().err


def test_remove_takes_it_back(db):
    make_admin.main([EMAIL])

    assert make_admin.main(["--remove", EMAIL]) == 0
    assert admins(db) == 0
