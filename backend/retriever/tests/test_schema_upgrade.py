"""Starting on a database made by an older version adds what is missing."""

from sqlalchemy import inspect

from database import Base, engine, prepare_schema
import models  # noqa: F401  (registers the tables)

# journal_entries as the first journal version made it
OLD_JOURNAL = (
    "CREATE TABLE journal_entries (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, "
    "entry_date DATE NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL, "
    "created_at TIMESTAMP, updated_at TIMESTAMP)"
)


def test_an_old_journal_table_gets_its_new_columns_and_their_index():
    Base.metadata.drop_all(bind=engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(OLD_JOURNAL)

    prepare_schema()
    prepare_schema()  # every later start

    found = inspect(engine)
    columns = {c["name"] for c in found.get_columns("journal_entries")}
    assert {"message_id", "conversation_id", "user_edited"} <= columns
    assert "ix_journal_entries_message_id" in {i["name"] for i in found.get_indexes("journal_entries")}


def test_an_empty_database_gets_everything():
    Base.metadata.drop_all(bind=engine)

    prepare_schema()

    assert inspect(engine).has_table("journal_entries")
