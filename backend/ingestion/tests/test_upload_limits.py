"""Size limits per file type and per user."""

import grpc
import pytest

import limits
import repository
from grpc_api import OK
from test_service import api, document_id_of, docx_bytes, store  # noqa: F401  (fixtures)

Code = grpc.StatusCode


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(limits, "MAX_TYPE_BYTES", {"pdf": 100, "docx": 100_000, "txt": 40, "md": 30})
    monkeypatch.setattr(limits, "MAX_TOTAL_BYTES", 100)


def pdf(size):
    return b"%PDF-" + b"x" * (size - 5)


@pytest.mark.parametrize("name,make,limit", [
    ("a.pdf", pdf, 100), ("a.txt", lambda n: b"t" * n, 40), ("a.md", lambda n: b"m" * n, 30),
])
def test_each_type_has_its_own_limit(api, small, name, make, limit):
    over = api.upload(make(limit + 1), name=name)

    assert over.code == Code.OUT_OF_RANGE
    assert over.detail == f"{name[2:].upper()} files can be at most {limit / 1024 / 1024:g} MB."
    assert repository.count_user_documents("user-a") == 0
    assert list(limits.UPLOAD_DIR.glob(".tmp-*")) == []
    assert api.upload(make(limit), name=name).code == OK


def test_docx_limit(api, small, monkeypatch):
    content = docx_bytes()
    monkeypatch.setitem(limits.MAX_TYPE_BYTES, "docx", len(content) - 1)

    assert api.upload(content, name="a.docx").code == Code.OUT_OF_RANGE


def test_the_default_limits():
    mb = 1024 * 1024
    assert limits.MAX_TYPE_BYTES == {"pdf": 10 * mb, "docx": 5 * mb, "txt": 2 * mb, "md": 2 * mb, "image": 5 * mb}
    assert limits.MAX_TOTAL_BYTES == 100 * mb


def test_the_total_per_user(api, small):
    for letter in "ab":
        assert api.upload(letter.encode() * 40, name=f"{letter}.txt").code == OK

    refused = api.upload(b"c" * 40, name="c.txt")

    assert refused.code == Code.OUT_OF_RANGE
    assert refused.detail.startswith("Not enough space: you can keep at most ")
    assert refused.detail.endswith(" MB. Delete a document first.")
    assert repository.count_user_documents("user-a") == 2
    assert api.upload(b"c" * 20, name="c.txt").code == OK  # exactly full


def test_another_users_files_are_not_counted(api, small):
    for letter in "ab":
        api.upload(letter.encode() * 40, name=f"{letter}.txt", user="user-b")

    assert api.upload(b"c" * 40, name="c.txt").code == OK
    assert repository.user_total_bytes("user-a") == 40


def test_the_same_file_again_is_fine_when_full(api, small, monkeypatch):
    first = document_id_of(api.upload(b"a" * 40, name="a.txt"))
    monkeypatch.setattr(limits, "MAX_TOTAL_BYTES", 40)

    assert document_id_of(api.upload(b"a" * 40, name="a.txt")) == first


def test_the_size_is_listed(api):
    api.upload(b"hello", name="a.txt")

    assert api.list().value.documents[0].size_bytes == 5
