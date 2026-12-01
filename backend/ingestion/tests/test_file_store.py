"""The optional storage bucket for original files: encrypted before upload,
fetched by the worker when the local copy is gone, removed with the document.
A fake S3 client stands in for the bucket; nothing leaves this machine."""

import pytest

import file_store
import jobs
import limits
import repository
from grpc_api import OK
from test_service import api, document_id_of, store  # noqa: F401  (fixtures)

import grpc

CONTENT = b"Quarterly salary review: confidential."
ENV = {
    "STORAGE_BUCKET": "docs",
    "AWS_ENDPOINT_URL_S3": "https://storage.example",
    "AWS_ACCESS_KEY_ID": "id",
    "AWS_SECRET_ACCESS_KEY": "secret",
    "AWS_REGION": "us-east-2",
}


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.down = False

    def _check(self):
        if self.down:
            raise ConnectionError("bucket unreachable")

    def put_object(self, Bucket, Key, Body):
        self._check()
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        self._check()
        if (Bucket, Key) not in self.objects:
            error = Exception("missing")
            error.response = {"Error": {"Code": "NoSuchKey"}}
            raise error
        body = self.objects[(Bucket, Key)]

        class Body:
            def read(self_inner):
                return body

        return {"Body": Body()}

    def delete_object(self, Bucket, Key):
        self._check()
        self.objects.pop((Bucket, Key), None)


@pytest.fixture(autouse=True)
def no_bucket(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    file_store._client = None
    yield
    file_store._client = None


@pytest.fixture
def bucket(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    fake = FakeS3()
    file_store._client = fake
    return fake


# ---------- settings ----------

def test_without_a_bucket_name_nothing_is_used():
    assert not file_store.enabled()
    file_store.check_configured()  # no error


@pytest.mark.parametrize("missing", [
    "AWS_ENDPOINT_URL_S3", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
])
def test_half_a_configuration_stops_the_start(monkeypatch, missing):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv(missing)

    with pytest.raises(RuntimeError, match=missing):
        file_store.check_configured()


def test_an_unencrypted_endpoint_is_refused(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "http://storage.example")

    with pytest.raises(RuntimeError, match="https"):
        file_store.check_configured()


def test_the_real_client_is_built_for_path_style_addresses(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)

    client = file_store._get_client()  # no network call is made

    assert client.meta.endpoint_url == "https://storage.example"
    assert client.meta.config.s3["addressing_style"] == "path"
    assert client.meta.config.request_checksum_calculation == "when_required"


# ---------- upload ----------

def test_an_upload_is_stored_encrypted_without_names(api, bucket):  # noqa: F811
    document_id = document_id_of(api.upload(content=CONTENT, name="salary.txt", user="user-a"))

    [((name, key), body)] = bucket.objects.items()
    assert name == "docs" and key.endswith(document_id)
    assert "salary" not in key and "user-a" not in key
    assert b"confidential" not in body and body != CONTENT


def test_if_the_bucket_is_down_the_upload_is_refused_and_nothing_is_left(api, bucket):  # noqa: F811
    bucket.down = True
    limits.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    before = set(limits.UPLOAD_DIR.iterdir())

    result = api.upload(content=b"only this test uploads this text")

    assert result.code == grpc.StatusCode.UNAVAILABLE
    assert repository.list_documents("user-a") == []
    assert set(limits.UPLOAD_DIR.iterdir()) == before


def test_without_a_bucket_uploads_work_as_before(api):  # noqa: F811
    assert api.upload(content=CONTENT).code == OK


# ---------- the worker ----------

def test_the_worker_fetches_the_file_when_the_local_copy_is_gone(api, bucket, monkeypatch):  # noqa: F811
    document_id = document_id_of(api.upload(content=CONTENT))
    (limits.UPLOAD_DIR / document_id).unlink()  # the host restarted
    seen = []

    def parse(path, source_type):
        with open(path, "rb") as handle:
            seen.append(handle.read())
        raise jobs.ParseError(limits.ERR_NO_TEXT)  # stop after reading

    monkeypatch.setattr(jobs, "parse_in_child", parse)
    repository.claim_next_job()
    jobs.process_document(document_id)

    assert seen == [CONTENT]
    assert not (limits.UPLOAD_DIR / document_id).exists()  # local copy removed
    assert len(bucket.objects) == 1                        # the original is kept


def test_a_job_whose_file_cannot_be_fetched_fails_safely(api, bucket):  # noqa: F811
    document_id = document_id_of(api.upload(content=CONTENT))
    (limits.UPLOAD_DIR / document_id).unlink()
    bucket.objects.clear()

    repository.claim_next_job()
    jobs.process_document(document_id)

    assert repository.get_document("user-a", document_id)["status"] == limits.FAILED


# ---------- delete ----------

def test_deleting_a_document_removes_the_original(api, bucket):  # noqa: F811
    document_id = document_id_of(api.upload(content=CONTENT))

    assert api.delete(document_id).code == OK
    assert bucket.objects == {}


def test_if_the_original_cannot_be_removed_the_document_stays(api, bucket):  # noqa: F811
    document_id = document_id_of(api.upload(content=CONTENT))
    bucket.down = True

    assert api.delete(document_id).code == grpc.StatusCode.UNAVAILABLE
    assert repository.get_document("user-a", document_id) is not None


def test_two_users_with_the_same_file_have_separate_objects(api, bucket):  # noqa: F811
    first = document_id_of(api.upload(content=CONTENT, user="user-a"))
    document_id_of(api.upload(content=CONTENT, user="user-b"))
    assert len(bucket.objects) == 2

    api.delete(first, user="user-a")

    assert len(bucket.objects) == 1
