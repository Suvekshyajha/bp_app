"""make_engine: Postgres when DATABASE_URL is set, SQLite otherwise, except
in production, where SQLite would lose all data at the next restart."""

import logging
import os
import subprocess
import sys
import time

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


# ---------- Quoted addresses and safe errors ----------

from sqlalchemy import Column, Integer, MetaData, Table  # noqa: E402

from common import db_check  # noqa: E402
from common.database import clean_database_url, create_schema, describe_url  # noqa: E402

SECRET = "SECRETPW"
GOOD = f"postgresql://user:{SECRET}@db.example:5432/app"


def no_secret_in(error: BaseException) -> bool:
    """The password is in neither the error nor anything chained to it."""

    seen = error
    while seen is not None:
        if SECRET in str(seen) or SECRET in repr(seen):
            return False
        seen = seen.__cause__ or (None if seen.__suppress_context__ else seen.__context__)
    return True


@pytest.mark.parametrize("raw", [
    GOOD, f"  {GOOD}  ", f'"{GOOD}"', f"'{GOOD}'", f' "{GOOD}" ',
])
def test_quotes_and_spaces_are_removed(raw):
    assert clean_database_url(raw) == GOOD


@pytest.mark.parametrize("raw", [f'"{GOOD}', f"'{GOOD}\"", ""])
def test_unmatched_quotes_are_left_alone(raw):
    assert clean_database_url(raw) == raw.strip()


@pytest.mark.parametrize("raw", ['""', "''", '" "'])
def test_quotes_around_nothing_mean_empty(raw):
    assert clean_database_url(raw) == ""


def test_a_quoted_url_reaches_postgres_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f'"{GOOD}"')
    chosen = []
    monkeypatch.setattr(database, "_postgres_engine", lambda url: chosen.append(url) or "pg")

    make_engine(tmp_path / "app.db")

    assert chosen == [GOOD]


def test_a_quoted_empty_url_counts_as_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", '""')

    with pytest.raises(RuntimeError, match="required in production"):
        make_engine(tmp_path / "app.db")


@pytest.mark.parametrize("bad", [
    f"postgresql://user:{SECRET}@db.example:notaport/app",   # unparseable
    f"mysql://user:{SECRET}@db.example/app",                 # wrong database
    f"user:{SECRET}@db.example/app",                         # no scheme
])
def test_a_bad_url_gives_a_safe_error(tmp_path, monkeypatch, bad):
    monkeypatch.setenv("DATABASE_URL", bad)

    with pytest.raises(ValueError) as caught:
        make_engine(tmp_path / "app.db")

    assert "DATABASE_URL" in str(caught.value)
    assert no_secret_in(caught.value)


def test_describe_url_shows_host_and_database_only():
    assert describe_url(GOOD) == "db.example:5432/app"
    assert describe_url("not a url") == "(unreadable address)"


def test_a_failed_connection_gives_a_safe_error(tmp_path, monkeypatch, caplog):
    # A real connection failure without a server: SQLite in a missing folder
    engine = database._sqlite_engine(tmp_path / "missing" / "app.db", None)
    monkeypatch.setattr(database, "describe_url", lambda url: "db.example/app")
    metadata = MetaData()
    Table("t", metadata, Column("id", Integer, primary_key=True))

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(RuntimeError) as caught:
            create_schema(engine, metadata)

    assert str(caught.value).startswith("Could not connect to the database at db.example/app")
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert SECRET not in caplog.text


# ---------- python -m common.db_check ----------

def test_db_check_needs_an_address(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert db_check.main() == 1
    assert "DATABASE_URL is not set" in capsys.readouterr().err


def test_db_check_reports_ok_without_the_password(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f'"{GOOD}"')
    # Any engine that can run SELECT 1 stands in for Postgres
    monkeypatch.setattr(database, "_postgres_engine",
                        lambda url: database._sqlite_engine(tmp_path / "x.db", None))

    assert db_check.main() == 0
    out = capsys.readouterr()
    assert out.out.strip() == "database ok: db.example:5432/app"
    assert SECRET not in out.out + out.err


def test_db_check_reports_a_failure_without_the_password(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", GOOD)
    monkeypatch.setattr(database, "_postgres_engine",
                        lambda url: database._sqlite_engine(tmp_path / "missing" / "x.db", None))

    assert db_check.main() == 1
    out = capsys.readouterr()
    assert "Could not connect to the database at db.example:5432/app" in out.err
    assert SECRET not in out.out + out.err


def test_a_service_can_have_its_own_database_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://other/db")  # the chat services' database: must not be used

    engine = make_engine(tmp_path / "records.db", url_var="RECORDS_DATABASE_URL")

    assert engine.dialect.name == "sqlite"


def test_production_names_the_setting_that_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")

    with pytest.raises(RuntimeError, match="RECORDS_DATABASE_URL"):
        make_engine(tmp_path / "records.db", url_var="RECORDS_DATABASE_URL")


# ---------- several processes that start at once with a new SQLite file ----------

_FIRST_START = """
import sys, time
from pathlib import Path
from sqlalchemy import Column, Index, Integer, MetaData, Table
from common.database import create_schema, make_engine

metadata = MetaData()
for n in range(25):
    table = Table(f"t{n}", metadata, Column("id", Integer, primary_key=True), Column("a", Integer))
    Index(f"i{n}", table.c.a)
engine = make_engine(Path(sys.argv[1]), busy_timeout_ms=5000)
time.sleep(max(0, float(sys.argv[2]) - time.time()))
create_schema(engine, metadata)
"""


def test_processes_that_start_together_do_not_create_a_table_twice(tmp_path):
    """The ingestion API and its worker do: one of them ended with "table documents already exists"."""

    environment = {key: value for key, value in os.environ.items() if key not in ("DATABASE_URL", "APP_ENV")}

    for attempt in range(3):
        start = str(time.time() + 3)
        processes = [
            subprocess.Popen([sys.executable, "-c", _FIRST_START, str(tmp_path / f"new{attempt}.db"), start],
                             env=environment, stderr=subprocess.PIPE, text=True)
            for _ in range(4)
        ]
        errors = [process.communicate(timeout=60)[1] for process in processes]

        assert [process.returncode for process in processes] == [0] * 4, "\n".join(error[-300:] for error in errors)
