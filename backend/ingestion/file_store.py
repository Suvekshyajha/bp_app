"""Original uploaded files, kept so they can be opened later.

They go to a folder on this machine (ORIGINALS_DIR), or to an S3-compatible
bucket when STORAGE_BUCKET is set (needed where the disk does not survive a
restart). KEEP_ORIGINALS=false keeps none. The API stores each upload before
queueing the job, the worker fetches it if the working copy is gone, and
deleting the document removes it.

Files are encrypted here, with the same keys as stored text. Their names hold
no file name and no readable user id.

Bucket settings: STORAGE_BUCKET, AWS_ENDPOINT_URL_S3 (https),
AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION.
"""

import hashlib
import os
import shutil
from pathlib import Path

from common.crypto import decrypt_bytes, encrypt_bytes

REQUIRED = ("AWS_ENDPOINT_URL_S3", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")

_client = None  # made on first use; tests put a fake here


def _setting(name: str) -> str:
    return os.getenv(name, "").strip().strip("\"'")


def _bucket() -> bool:
    return bool(_setting("STORAGE_BUCKET"))


def enabled() -> bool:
    return _bucket() or _setting("KEEP_ORIGINALS").lower() != "false"


def _folder_path(user_id: str, document_id: str) -> Path:
    root = _setting("ORIGINALS_DIR") or Path(__file__).resolve().parent / "data" / "originals"
    return Path(root) / _key(user_id, document_id)


def _write(path, data: bytes) -> None:
    """All or nothing: a crash never leaves half a file under the real name."""

    partial = f"{path}.part"

    try:
        with open(partial, "wb") as handle:
            handle.write(data)
        os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def check_configured() -> None:
    """Call at start up: a half-set bucket stops the service with one clear
    message (never showing a value) instead of failing at the first upload."""

    if not _bucket():
        return

    missing = [name for name in REQUIRED if not _setting(name)]

    if missing:
        raise RuntimeError(f"STORAGE_BUCKET is set, so {', '.join(missing)} must be set too.")

    if not _setting("AWS_ENDPOINT_URL_S3").startswith("https://"):
        raise RuntimeError("AWS_ENDPOINT_URL_S3 must be an https:// address.")


def _get_client():
    global _client

    if _client is None:
        check_configured()

        # Imported here: it costs memory, and most local runs have no bucket
        import boto3
        from botocore.config import Config

        _client = boto3.client(
            "s3",
            endpoint_url=_setting("AWS_ENDPOINT_URL_S3"),
            aws_access_key_id=_setting("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=_setting("AWS_SECRET_ACCESS_KEY"),
            region_name=_setting("AWS_REGION") or "us-east-1",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},  # the only style Neon accepts
                # Extra checksum headers are not supported by every S3 clone
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                connect_timeout=10,
                read_timeout=20,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    return _client


def _key(user_id: str, document_id: str) -> str:
    owner = hashlib.sha256(user_id.encode()).hexdigest()[:32]
    return f"documents/{owner}/{document_id}"


def put(user_id: str, document_id: str, path) -> None:
    """Store the file at `path`, encrypted."""

    with open(path, "rb") as handle:
        data = encrypt_bytes(handle.read())

    if not _bucket():
        target = _folder_path(user_id, document_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        _write(target, data)
        return

    _get_client().put_object(
        Bucket=_setting("STORAGE_BUCKET"), Key=_key(user_id, document_id), Body=data
    )


def fetch(user_id: str, document_id: str, path) -> None:
    """Write the stored file, decrypted, to `path`. Raises if it is missing."""

    if not _bucket():
        stored = _folder_path(user_id, document_id).read_bytes()
    else:
        reply = _get_client().get_object(
            Bucket=_setting("STORAGE_BUCKET"), Key=_key(user_id, document_id)
        )
        stored = reply["Body"].read()

    _write(path, decrypt_bytes(stored))


def delete(user_id: str, document_id: str) -> None:
    """Remove the stored file. Safe to call twice."""

    if not _bucket():
        _folder_path(user_id, document_id).unlink(missing_ok=True)
        return

    _get_client().delete_object(
        Bucket=_setting("STORAGE_BUCKET"), Key=_key(user_id, document_id)
    )


def delete_user(user_id: str) -> None:
    """Remove every stored file of the user, also one that no row knows (left by a crash). Safe to call twice."""

    folder = _key(user_id, "")  # "documents/<owner>/": the slash keeps it to this owner

    if not _bucket():
        shutil.rmtree(_folder_path(user_id, "x").parent, ignore_errors=False, onexc=_missing_is_fine)
        return

    client, bucket = _get_client(), _setting("STORAGE_BUCKET")

    # The first page again and again, until nothing is left in it
    while found := client.list_objects_v2(Bucket=bucket, Prefix=folder).get("Contents"):
        for item in found:
            client.delete_object(Bucket=bucket, Key=item["Key"])


def _missing_is_fine(function, path, error) -> None:
    if not isinstance(error, FileNotFoundError):
        raise error
