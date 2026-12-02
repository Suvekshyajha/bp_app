"""Original files kept encrypted in a local folder."""

import pytest
from sqlalchemy import inspect

import file_store
import repository
from common.crypto import decrypt_bytes
from grpc_api import OK
from test_service import api, document_id_of, store  # noqa: F401  (fixtures)

import grpc

CONTENT = b"Quarterly salary review: confidential."


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path):
    root = tmp_path / "originals"
    monkeypatch.setenv("KEEP_ORIGINALS", "true")
    monkeypatch.setenv("ORIGINALS_DIR", str(root))
    monkeypatch.delenv("STORAGE_BUCKET", raising=False)
    return root


def files(root):
    return [path for path in root.rglob("*") if path.is_file()]


def test_upload_keeps_an_encrypted_original(api, folder):
    document_id_of(api.upload(CONTENT, name="salary.txt"))

    [kept] = files(folder)
    assert kept.read_bytes() != CONTENT
    assert decrypt_bytes(kept.read_bytes()) == CONTENT
    inside = str(kept.relative_to(folder))
    assert "user-a" not in inside and "salary" not in inside


def test_the_row_records_size(api):
    document_id = document_id_of(api.upload(CONTENT))

    document = repository.get_document_by_id(document_id)
    assert document["size_bytes"] == len(CONTENT)
    assert document["has_original"] is True


def test_delete_removes_the_original(api, folder):
    document_id = document_id_of(api.upload(CONTENT))

    assert api.delete(document_id).code == OK
    assert files(folder) == []


def test_a_failed_save_leaves_no_row(api, folder, monkeypatch):
    def broken(*args):
        raise OSError("disk full")

    monkeypatch.setattr(file_store, "put", broken)

    assert api.upload(CONTENT).code == grpc.StatusCode.UNAVAILABLE
    assert repository.count_user_documents("user-a") == 0
    assert files(folder) == []


def test_keeping_originals_can_be_switched_off(api, folder, monkeypatch):
    monkeypatch.setenv("KEEP_ORIGINALS", "false")

    document_id = document_id_of(api.upload(CONTENT))

    assert repository.get_document_by_id(document_id)["has_original"] is False
    assert files(folder) == []


def test_old_database_gets_the_new_columns(session_factory):
    from database import engine, migrate_schema

    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE documents DROP COLUMN size_bytes")
        connection.exec_driver_sql("ALTER TABLE documents DROP COLUMN has_original")

    migrate_schema()

    names = {column["name"] for column in inspect(engine).get_columns("documents")}
    assert {"size_bytes", "has_original"} <= names
