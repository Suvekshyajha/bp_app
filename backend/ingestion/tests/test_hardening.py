"""Jobs that keep killing the worker, and uploads that arrive together."""

import threading
import time
from datetime import timedelta

import pytest

import limits
import qdrant_docs
import repository
from fakes import FakeQdrant
from grpc_api import OK, Api


@pytest.fixture
def api(session_factory, monkeypatch):
    monkeypatch.setattr(qdrant_docs, "client", FakeQdrant())
    running = Api()
    yield running
    running.close()


def add():
    return repository.create_document("user-a", "a" * 64, "a.txt", "txt")[0]


def crash(document_id):
    """The worker took the job and died: make the claim old and recover it."""
    from database import SessionLocal
    from models import Document

    assert repository.claim_next_job()["id"] == document_id

    with SessionLocal() as db:
        row = db.get(Document, document_id)
        row.started_at = row.started_at - timedelta(hours=2)
        db.commit()

    return repository.requeue_stale(max_age_seconds=3600)


def test_a_job_that_keeps_crashing_the_worker_ends_as_failed(session_factory):
    document = add()

    for _ in range(limits.MAX_JOB_ATTEMPTS - 1):
        assert crash(document["id"]) == 1

    assert crash(document["id"]) == 0

    ended = repository.get_document_by_id(document["id"])
    assert ended["status"] == limits.FAILED
    assert ended["error"] == limits.ERR_UNSUPPORTED
    assert repository.claim_next_job() is None


def test_uploading_a_failed_document_again_gives_it_new_attempts(session_factory):
    document = add()
    for _ in range(limits.MAX_JOB_ATTEMPTS):
        crash(document["id"])

    add()

    assert crash(document["id"]) == 1


def test_uploads_that_arrive_together_cannot_pass_the_document_limit(api, monkeypatch):
    monkeypatch.setattr(limits, "MAX_DOCS_PER_USER", 1)
    real_count = repository.count_user_documents

    def slow_count(user_id):
        found = real_count(user_id)
        time.sleep(0.3)  # widen the gap between the check and the insert
        return found

    monkeypatch.setattr(repository, "count_user_documents", slow_count)
    codes = []
    threads = [
        threading.Thread(target=lambda n=n: codes.append(api.upload(content=f"file {n}".encode()).code))
        for n in range(3)
    ]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert codes.count(OK) == 1
    assert len(repository.list_documents("user-a")) == 1
