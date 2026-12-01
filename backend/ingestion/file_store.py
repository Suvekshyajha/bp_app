"""Original uploaded files in an S3-compatible bucket (for example Neon Object
Storage). Optional: used only when STORAGE_BUCKET is set.

The host's disk does not survive a restart. With a bucket, the API stores each
upload there before queueing the job, the worker fetches it if the local copy
is gone, and deleting the document removes it.

Files are encrypted here, with the same keys as stored text, so the storage
provider only ever holds ciphertext. Object names hold no file name and no
readable user id.

Settings: STORAGE_BUCKET, AWS_ENDPOINT_URL_S3 (https), AWS_ACCESS_KEY_ID,
AWS_SECRET_ACCESS_KEY, AWS_REGION.
"""

import hashlib
import os

from common.crypto import decrypt_bytes, encrypt_bytes

REQUIRED = ("AWS_ENDPOINT_URL_S3", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")

_client = None  # made on first use; tests put a fake here


def _setting(name: str) -> str:
    return os.getenv(name, "").strip().strip("\"'")


def enabled() -> bool:
    return bool(_setting("STORAGE_BUCKET"))


def check_configured() -> None:
    """Call at start up: a half-set bucket stops the service with one clear
    message (never showing a value) instead of failing at the first upload."""

    if not enabled():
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

    _get_client().put_object(
        Bucket=_setting("STORAGE_BUCKET"), Key=_key(user_id, document_id), Body=data
    )


def fetch(user_id: str, document_id: str, path) -> None:
    """Write the stored file, decrypted, to `path`. Raises if it is missing."""

    reply = _get_client().get_object(
        Bucket=_setting("STORAGE_BUCKET"), Key=_key(user_id, document_id)
    )
    data = decrypt_bytes(reply["Body"].read())

    partial = f"{path}.part"

    with open(partial, "wb") as handle:
        handle.write(data)

    os.replace(partial, path)


def delete(user_id: str, document_id: str) -> None:
    """Remove the stored file. Safe to call twice."""

    _get_client().delete_object(
        Bucket=_setting("STORAGE_BUCKET"), Key=_key(user_id, document_id)
    )
