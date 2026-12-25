"""A records database made before a column existed gets it at start, with its rows kept."""

from datetime import date

import database
import study_repo

OLD = "topic", "origin"


def columns():
    with database.engine.connect() as db:
        return {row[1] for row in db.exec_driver_sql("PRAGMA table_info(study_cards)")}


def test_an_older_database_gets_the_new_columns_and_keeps_its_cards():
    given = {"chunk_index": 0, "page": 1, "passage": "Passage.", "question": "Old?", "answer": "Yes."}
    study_repo.save_cards("u1", "doc-1", "a.pdf", [given], date(2026, 12, 24))

    with database.engine.begin() as db:
        for name in OLD:
            db.exec_driver_sql(f"ALTER TABLE study_cards DROP COLUMN {name}")

    assert not columns() & set(OLD)

    database.prepare_schema()
    database.prepare_schema()  # running it twice is fine

    assert set(OLD) <= columns()
    found = study_repo.for_document("u1", "doc-1", 5)
    assert [(c["question"], c["topic"], c["origin"]) for c in found] == [("Old?", "", "notes")]


def test_older_lists_and_entries_get_an_empty_space_and_are_kept():
    import journal_repo
    import tracker_lists

    tracker_lists.create_list("u1", "Groceries", "spending")
    journal_repo.save_entry("u1", "entry-1", "Day", "Text.", date(2026, 12, 1), 0, [])

    tables = ("tracker_lists", "journal_entries")

    with database.engine.begin() as db:
        for table in tables:
            db.exec_driver_sql(f"DROP INDEX IF EXISTS ix_{table}_space_id")
            db.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN space_id")

    database.prepare_schema()
    database.prepare_schema()

    with database.engine.connect() as db:
        for table in tables:
            assert set(db.exec_driver_sql(f"SELECT space_id FROM {table}").scalars()) == {None}

    assert "Groceries" in [item["name"] for item in tracker_lists.all_lists("u1")]
    assert journal_repo.get_entry("u1", "entry-1")["content"] == "Text."
