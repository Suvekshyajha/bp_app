"""make_engine: Postgres when DATABASE_URL is set, SQLite otherwise, except
in production, where SQLite would lose all data at the next restart."""

import logging

import pytest

from common import database
from common.database import make_engine


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("APP_ENV", "DATABASE_URL", "ALLOW_SQLITE_IN_PRODUCTION"):
        monkeypatch.delenv(name, raising=False)


def test_development_without_a_url_uses_sqlite(tmp_path):
    engine = make_engine(tmp_path / "app.db")

    assert engine.dialect.name == "sqlite"


def test_production_without_a_url_refuses_to_start(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")

    with pytest.raises(RuntimeError, match="DATABASE_URL is required in production"):
        make_engine(tmp_path / "app.db")

    assert not (tmp_path / "app.db").exists()


@pytest.mark.parametrize("value", ["production", "Production", " production "])
def test_the_production_flag_ignores_case_and_spaces(tmp_path, monkeypatch, value):
    monkeypatch.setenv("APP_ENV", value)

    with pytest.raises(RuntimeError):
        make_engine(tmp_path / "app.db")


def test_a_blank_url_counts_as_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "   ")

    with pytest.raises(RuntimeError):
        make_engine(tmp_path / "app.db")


def test_production_with_a_url_uses_postgres(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@db.example/app")
    # The Postgres driver is not installed with shared_common alone (CI), and
    # this test is about the choice, not the engine itself
    chosen = []
    monkeypatch.setattr(database, "_postgres_engine", lambda url: chosen.append(url) or "pg")

    assert make_engine(tmp_path / "app.db") == "pg"
    assert chosen == ["postgresql://user:secret@db.example/app"]
    assert not (tmp_path / "app.db").exists()


def test_the_override_allows_sqlite_with_a_warning(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_SQLITE_IN_PRODUCTION", "true")

    with caplog.at_level(logging.WARNING, logger=database.__name__):
        engine = make_engine(tmp_path / "app.db")

    assert engine.dialect.name == "sqlite"
    assert "lost at every restart" in caplog.text


def test_the_override_must_be_exactly_true(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_SQLITE_IN_PRODUCTION", "yes")

    with pytest.raises(RuntimeError):
        make_engine(tmp_path / "app.db")
