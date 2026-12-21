"""Journal entries: saving, finding by date and text, ownership, encryption."""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import text

import journal_repo as journal
from database import Base, SessionLocal, engine

USER, OTHER = "u1", "u2"


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def save(title="Title", content="Body", day=date(2026, 11, 20), user=USER, entry_id=None):
    return journal.save_entry(user, entry_id or str(uuid.uuid4()), title, content, day)


def listed(user=USER, **options):
    return journal.list_entries(user, **options)


def test_a_saved_entry_can_be_opened():
    entry = save("Proposal", "Finished the client proposal.")

    opened = journal.get_entry(USER, entry["id"])

    assert opened["title"] == "Proposal"
    assert opened["content"] == "Finished the client proposal."
    assert opened["entry_date"] == date(2026, 11, 20)


def test_saving_the_same_id_again_edits_instead_of_adding():
    first = save("One", "a")
    save("Two", "b", entry_id=first["id"])

    assert listed()["total"] == 1
    assert journal.get_entry(USER, first["id"])["title"] == "Two"


def test_date_range_includes_both_ends_newest_first():
    for number in (1, 2, 3, 4):
        save(f"d{number}", day=date(2026, 11, number))

    found = listed(date_from=date(2026, 11, 2), date_to=date(2026, 11, 3))

    assert [item["title"] for item in found["items"]] == ["d3", "d2"]
    assert (found["total"], found["matched"]) == (4, 2)


@pytest.mark.parametrize("query", ["PROPOSAL", "client work"])
def test_search_looks_in_title_and_content_ignoring_case(query):
    save("Proposal", "Long day of client work")
    save("Garden", "Planted tomatoes")

    assert [i["title"] for i in listed(query=query)["items"]] == ["Proposal"]


def test_nothing_matching_gives_an_empty_list_but_keeps_the_total():
    save()

    found = listed(query="nothing like this")

    assert found == {"items": [], "total": 1, "matched": 0}


def test_the_list_holds_short_previews_without_markers():
    save(content="**Bold** start\n- item " + "x" * 500)

    item = listed(limit=1000)["items"][0]

    assert item["preview"].startswith("Bold start item")
    assert len(item["preview"]) <= journal.PREVIEW_CHARS
    assert "content" not in item


def test_limit_cuts_the_list_but_not_the_count():
    for number in range(7):
        save(day=date(2026, 11, 1) + timedelta(days=number))

    found = listed(limit=5)

    assert (len(found["items"]), found["matched"]) == (5, 7)


def test_another_user_cannot_read_change_or_delete_an_entry():
    entry = save("Mine")

    with pytest.raises(journal.EntryNotFound):
        journal.get_entry(OTHER, entry["id"])
    with pytest.raises(journal.EntryNotFound):
        save("Stolen", user=OTHER, entry_id=entry["id"])

    assert journal.delete_entry(OTHER, entry["id"]) is False
    assert listed(OTHER)["items"] == []
    assert journal.get_entry(USER, entry["id"])["title"] == "Mine"


def test_delete_removes_the_entry():
    entry = save()

    assert journal.delete_entry(USER, entry["id"]) is True
    assert listed()["total"] == 0


def test_title_and_text_are_encrypted_in_the_database():
    save("Secret title", "Secret body")

    with SessionLocal() as db:
        row = db.execute(text("SELECT title, content FROM journal_entries")).one()

    assert "Secret" not in row[0] + row[1]


def test_a_user_can_keep_only_so_many_entries(monkeypatch):
    monkeypatch.setattr(journal, "MAX_ENTRIES_PER_USER", 1)
    first = save()
    save("edit still works", entry_id=first["id"])

    with pytest.raises(journal.TooManyEntries):
        save()


@pytest.mark.parametrize("title,content,day", [
    ("", "  ", date(2026, 11, 1)),
    ("t" * 201, "", date(2026, 11, 1)),
    ("", "c" * 10_001, date(2026, 11, 1)),
    ("t", "", date(1969, 12, 31)),
    ("t", "", date.today() + timedelta(days=3)),
])
def test_empty_too_long_or_impossibly_dated_entries_are_refused(title, content, day):
    with pytest.raises(journal.InvalidEntry):
        save(title, content, day)
