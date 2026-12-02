"""An old database gets the columns for continued chats."""

from sqlalchemy import create_engine, inspect, text

import database

NEW = {"continued_from", "continued_to", "carried_summary", "carried_version"}


def test_migrate_schema_adds_the_continue_columns(tmp_path, monkeypatch):
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")

    with old.begin() as connection:
        connection.execute(text("CREATE TABLE conversations (id VARCHAR PRIMARY KEY, user_id VARCHAR, title TEXT)"))

    monkeypatch.setattr(database, "engine", old)

    database.migrate_schema()

    names = {column["name"] for column in inspect(old).get_columns("conversations")}
    assert NEW <= names
