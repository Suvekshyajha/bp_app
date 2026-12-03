"""backend/backup.py: a dated copy of the databases and the originals."""

import importlib.util
import sqlite3
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "backup_under_test", Path(__file__).resolve().parents[2] / "backup.py"
)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)


def make_database(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("CREATE TABLE t (v TEXT)")
    connection.execute("INSERT INTO t VALUES (?)", (value,))
    connection.commit()
    return connection  # left open: the app may be running


def read(path):
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT v FROM t").fetchone()[0]
    finally:
        connection.close()


def test_a_backup_holds_the_rows_and_the_files(tmp_path):
    first = make_database(tmp_path / "orchestrator" / "chat.db", "accounts")
    second = make_database(tmp_path / "retriever" / "chat.db", "chats")
    originals = tmp_path / "originals"
    (originals / "documents" / "abc").mkdir(parents=True)
    (originals / "documents" / "abc" / "one").write_bytes(b"secret bytes")

    made = tool.backup(tmp_path / "backups", [first_path(tmp_path, "orchestrator"), first_path(tmp_path, "retriever")], originals)

    assert made.parent == tmp_path / "backups"
    assert read(made / "orchestrator" / "chat.db") == "accounts"
    assert read(made / "retriever" / "chat.db") == "chats"
    assert (made / "originals" / "documents" / "abc" / "one").read_bytes() == b"secret bytes"
    first.close()
    second.close()


def first_path(root, service):
    return root / service / "chat.db"


def test_what_is_missing_is_skipped_with_a_message(tmp_path, capsys):
    made = tool.backup(tmp_path / "backups", [tmp_path / "nowhere" / "x.db"], tmp_path / "none")

    assert made.is_dir()
    assert "x.db not found, skipped" in capsys.readouterr().out
    assert not (tmp_path / "nowhere").exists()


def test_two_backups_never_share_a_folder(tmp_path):
    first = tool.backup(tmp_path / "backups", [], tmp_path / "none")
    second = tool.backup(tmp_path / "backups", [], tmp_path / "none")

    assert first != second
