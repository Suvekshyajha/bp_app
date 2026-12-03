"""Original files kept encrypted in a local folder."""

import pytest
from sqlalchemy import inspect

import file_store
import limits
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


# ---------- getting it back ----------

Code = grpc.StatusCode
GONE = "The original file is not available."


def test_the_owner_gets_the_exact_bytes(api):
    content = b"line\n" * 600_000  # more than one piece; patched limits not needed
    content = content[: 1024 * 1024 + 5]
    document_id = document_id_of(api.upload(content, block=64 * 1024))

    result = api.get_file(document_id)

    assert result.code == OK, result.detail
    assert result.value == content


def test_no_working_copy_is_left(api):
    document_id = document_id_of(api.upload(CONTENT))
    before = sorted(limits.UPLOAD_DIR.iterdir())

    api.get_file(document_id)

    assert sorted(limits.UPLOAD_DIR.iterdir()) == before


def test_another_user_and_an_unknown_id_find_nothing(api):
    document_id = document_id_of(api.upload(CONTENT))

    assert api.get_file(document_id, user="user-b").code == Code.NOT_FOUND
    assert api.get_file("missing").code == Code.NOT_FOUND
    assert api.get_file(document_id, token="wrong").code == Code.UNAUTHENTICATED
    assert api.get_file(document_id, user=None).code == Code.PERMISSION_DENIED


@pytest.mark.parametrize("damage", ["removed", "unreadable", "never kept"])
def test_a_lost_original_is_not_found_and_the_document_stays(api, folder, monkeypatch, damage):
    if damage == "never kept":
        monkeypatch.setenv("KEEP_ORIGINALS", "false")
    document_id = document_id_of(api.upload(CONTENT))
    if damage == "removed":
        files(folder)[0].unlink()
    if damage == "unreadable":
        files(folder)[0].write_bytes(b"not encrypted with our key")

    result = api.get_file(document_id)

    assert (result.code, result.detail) == (Code.NOT_FOUND, GONE)
    assert api.get(document_id).code == OK


def test_the_flags_follow_the_report(api):
    document_id = document_id_of(api.upload(CONTENT))
    listed = api.get(document_id).value
    assert listed.has_original and not listed.scanned

    repository.save_report(document_id, '{"ocr_pages": 1}')
    assert api.get(document_id).value.scanned

    repository.save_report(document_id, '{"ocr_skipped_pages": 2}')
    assert api.get(document_id).value.scanned
