"""The ingestion gRPC service (proto/ingest.proto): upload, list, get, delete.

Never imports the embedding model or the worker: this process stays light.
Every lookup is by (user_id, document_id), so a document of another user is
answered exactly like a missing one (NOT_FOUND, same message).
"""

import functools
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid

import grpc

import auth
import doc_spaces
import file_store
import image_guard
import image_strip
import ingest_pb2
import ingest_pb2_grpc
import limits
import qdrant_docs
import repository
from auth import Refused
from common.log import set_request_id
from parsers import ParseError, check_file_signature, source_type_from_filename

logger = logging.getLogger(__name__)

MAX_FILENAME_CHARS = 120

Code = grpc.StatusCode


def _not_found() -> Refused:
    return Refused(Code.NOT_FOUND, "Document not found.")


def _too_large() -> Refused:
    return Refused(Code.OUT_OF_RANGE, f"File is larger than {limits.MAX_UPLOAD_MB} MB.")


def _space_id(value: str) -> str:
    """A space's id, or "" for none. Whether the space is the user's is checked by the orchestrator; here a
    wrong one can only ever match the user's own rows."""

    if not value:
        return ""

    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise Refused(Code.INVALID_ARGUMENT, "Invalid space.") from None


def _index_unreachable(action: str, error: Exception) -> Refused:
    logger.error("Could not %s: %s", action, type(error).__name__)
    return Refused(Code.UNAVAILABLE, "The search index is not reachable. Try again in a moment.")


def _megabytes(size: int) -> str:
    return f"{size / 1024 / 1024:g}"


def _clean_filename(raw: str | None) -> str:
    """No folders and no control characters. (Cut to 120 characters later, after
    the extension has been read.)"""

    name = os.path.basename((raw or "").replace("\\", "/"))
    return re.sub(r"[\x00-\x1f\x7f]", "", name).strip()


def _chunking_summary(report_json: str | None):
    if not report_json:
        return None
    try:
        report = json.loads(report_json)
    except ValueError:
        return None
    return ingest_pb2.ChunkingSummary(
        strategy_used=report.get("used_strategy"),
        fallback_reason=report.get("fallback_reason") or "",
        chunk_count=report.get("chunk_count"),
        ocr_skipped_pages=report.get("ocr_skipped_pages", 0),
    )


def _was_scanned(report_json: str | None) -> bool:
    try:
        report = json.loads(report_json or "{}")
    except ValueError:
        return False
    return bool(report.get("ocr_pages") or report.get("ocr_skipped_pages"))


def _public(document: dict) -> ingest_pb2.Document:
    created = document["created_at"]
    return ingest_pb2.Document(
        id=document["id"],
        filename=document["filename"],
        status=document["status"],
        stage=document["stage"],  # None leaves an optional field unset
        error=document["error"],
        chunk_count=document["chunk_count"],
        size_bytes=document["size_bytes"],
        has_original=document["has_original"],
        scanned=_was_scanned(document["report"]),
        space_id=document["space_id"],
        created_at=created.isoformat() + "Z" if created else None,
        chunking=_chunking_summary(document["report"]),
    )


def _short(document: dict) -> ingest_pb2.Document:
    return ingest_pb2.Document(
        id=document["id"], filename=document["filename"], status=document["status"]
    )


def _remove(path) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


_upload_locks: dict[str, threading.Lock] = {}
_upload_locks_guard = threading.Lock()


def _upload_lock(user_id: str) -> threading.Lock:
    with _upload_locks_guard:
        return _upload_locks.setdefault(user_id, threading.Lock())


def _call(method):
    """Around every call: the request id, the caller check, one result line, and
    refusals turned into gRPC status codes."""

    name = method.__name__

    @functools.wraps(method)
    def wrapped(self, request, context):
        metadata = dict(context.invocation_metadata() or ())
        set_request_id(metadata.get("x-request-id"))
        started = time.monotonic()

        try:
            user_id = auth.require_user(metadata)
            response = method(self, request, user_id)

        except Refused as refusal:
            logger.warning(
                "%s refused: %s: %s (%d ms)",
                name, refusal.code.name, refusal.detail,
                int((time.monotonic() - started) * 1000),
            )
            context.abort(refusal.code, refusal.detail)

        except Exception:
            logger.exception("%s crashed", name)
            context.abort(Code.INTERNAL, "Internal error.")

        logger.info("%s -> OK (%d ms)", name, int((time.monotonic() - started) * 1000))
        return response

    return wrapped


def _stream_call(method):
    """_call for a method that answers with a stream of messages."""

    name = method.__name__

    @functools.wraps(method)
    def wrapped(self, request, context):
        metadata = dict(context.invocation_metadata() or ())
        set_request_id(metadata.get("x-request-id"))
        started = time.monotonic()

        try:
            user_id = auth.require_user(metadata)
            yield from method(self, request, user_id)

        except Refused as refusal:
            logger.warning(
                "%s refused: %s: %s (%d ms)",
                name, refusal.code.name, refusal.detail,
                int((time.monotonic() - started) * 1000),
            )
            context.abort(refusal.code, refusal.detail)

        except Exception:
            logger.exception("%s crashed", name)
            context.abort(Code.INTERNAL, "Internal error.")

        logger.info("%s -> OK (%d ms)", name, int((time.monotonic() - started) * 1000))

    return wrapped


class DocumentService(ingest_pb2_grpc.DocumentServiceServicer):

    @_call
    def Upload(self, requests, user_id: str):
        first = next(requests, None)
        if first is None or first.WhichOneof("part") != "info":
            raise Refused(Code.INVALID_ARGUMENT, "The file name must be sent first.")

        space_id = _space_id(first.info.space_id)
        full_name = _clean_filename(first.info.filename)
        source_type = source_type_from_filename(full_name)
        if not full_name or source_type is None:
            logger.warning("Upload refused: unsupported or missing file type.")
            raise Refused(Code.INVALID_ARGUMENT, "Only .pdf, .docx, .txt, .md, .png, .jpg and .webp files are accepted.")
        stem, extension = os.path.splitext(full_name)
        # Cut before the extension: the Library and the download need it
        filename = (
            full_name if len(full_name) <= MAX_FILENAME_CHARS
            else stem[:MAX_FILENAME_CHARS - len(extension)] + extension
        )
        logger.debug(f"Upload received (type {source_type}).")

        limits.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        temporary = limits.UPLOAD_DIR / f".tmp-{uuid.uuid4().hex}"

        try:
            # Copy while counting bytes and hashing; stop as soon as it is too big
            digest = hashlib.sha256()
            size = 0
            with open(temporary, "wb") as out:
                for message in requests:
                    block = message.chunk
                    size += len(block)
                    if size > limits.MAX_TYPE_BYTES[source_type]:
                        logger.warning("Upload refused: over the limit for %s files.", source_type)
                        raise Refused(
                            Code.OUT_OF_RANGE,
                            f"{source_type.upper()} files can be at most "
                            f"{_megabytes(limits.MAX_TYPE_BYTES[source_type])} MB.",
                        )
                    if size > limits.MAX_UPLOAD_BYTES:
                        logger.warning(f"Upload refused: the file is larger than {limits.MAX_UPLOAD_MB} MB.")
                        raise _too_large()
                    digest.update(block)
                    out.write(block)

            if size == 0:
                logger.warning("Upload refused: the file is empty.")
                raise Refused(Code.INVALID_ARGUMENT, "The file is empty.")

            logger.debug(f"Copied the upload to a temporary file ({size} bytes).")

            try:
                check_file_signature(str(temporary), source_type)
            except ParseError as error:
                if error.code == limits.ERR_TOO_LARGE:
                    logger.warning("Upload refused: the file has too much text.")
                    too_much = (
                        "The picture is too large in pixels. Make it smaller and try again."
                        if source_type == "image" else "The file has too much text."
                    )
                    raise Refused(Code.OUT_OF_RANGE, too_much) from None
                logger.warning(f"File signature check failed (expected {source_type}, code {error.code}).")
                raise Refused(Code.INVALID_ARGUMENT, "The file content does not match its type.") from None

            logger.debug("File signature check passed.")

            # A picture is stored without place data, notes or anything appended
            if source_type == "image":
                try:
                    size = image_strip.strip_file(str(temporary))
                except image_guard.BadImage:
                    logger.warning("Upload refused: the picture file is damaged.")
                    raise Refused(Code.INVALID_ARGUMENT, "The file content does not match its type.") from None

            file_hash = digest.hexdigest()
            document_id = repository.make_document_id(user_id, file_hash)

            # One upload of a user at a time from here, so two that arrive
            # together cannot both pass a limit before either is counted
            with _upload_lock(user_id):
                # The same user and the same file again: nothing new, unless it had failed
                existing = repository.get_document(user_id, document_id)
                if existing is not None and existing["status"] == limits.FAILED:
                    logger.info(f"Re-upload: document {document_id} had failed before.")

                if existing is not None and existing["status"] != limits.FAILED:
                    logger.info(f"Duplicate upload: document {document_id} is already {existing['status']}.")
                    return ingest_pb2.UploadResponse(document=_public(existing), existing=True)

                if existing is None and repository.count_user_documents(user_id) >= limits.MAX_DOCS_PER_USER:
                    logger.warning(f"Upload refused: document limit ({limits.MAX_DOCS_PER_USER}) reached.")
                    raise Refused(
                        Code.FAILED_PRECONDITION,
                        f"You can keep at most {limits.MAX_DOCS_PER_USER} documents. Delete one first.",
                    )

                # A failed document being queued again is already counted
                if existing is None and repository.user_total_bytes(user_id) + size > limits.MAX_TOTAL_BYTES:
                    logger.warning("Upload refused: the user's space is full.")
                    raise Refused(
                        Code.OUT_OF_RANGE,
                        f"Not enough space: you can keep at most {_megabytes(limits.MAX_TOTAL_BYTES)} MB. "
                        "Delete a document first.",
                    )

                # The file goes in place BEFORE the row exists, so the worker never
                # picks up a job whose file is missing
                os.replace(temporary, limits.UPLOAD_DIR / document_id)

                # Also before the row exists: the job may run after a restart that
                # wiped the local copy
                if file_store.enabled():
                    try:
                        file_store.put(user_id, document_id, limits.UPLOAD_DIR / document_id)
                    except Exception as error:
                        logger.error("Could not store an original: %s", type(error).__name__)
                        _remove(limits.UPLOAD_DIR / document_id)
                        raise Refused(
                            Code.UNAVAILABLE,
                            "File storage is not reachable. Try again in a moment.",
                        ) from None

                document, created = repository.create_document(
                    user_id, file_hash, filename, source_type,
                    size_bytes=size, has_original=file_store.enabled(), space_id=space_id,
                )
                if not created and document["status"] not in (limits.PENDING, limits.PROCESSING):
                    logger.debug(f"Upload lost a race with a finished upload of document {document_id}.")
                    _remove(limits.UPLOAD_DIR / document_id)  # lost a race with a finished upload
                    return ingest_pb2.UploadResponse(document=_public(document), existing=True)

            logger.info(f"Document {document['id']} ({size} bytes) {'queued for processing' if created else 'already in progress'}.")
            return ingest_pb2.UploadResponse(document=_short(document), queued=created)

        finally:
            _remove(temporary)

    @_call
    def ListDocuments(self, request, user_id: str):
        return ingest_pb2.ListDocumentsResponse(
            documents=[
                _public(document)
                for document in repository.list_documents(user_id, _space_id(request.space_id))
            ]
        )

    @_call
    def MoveDocument(self, request, user_id: str):
        space_id = _space_id(request.space_id)

        try:
            document = doc_spaces.move(user_id, request.document_id, space_id)
        except Exception as error:
            raise _index_unreachable("move a document", error) from None

        if document is None:
            raise _not_found()
        return _public(document)

    @_call
    def ClearSpace(self, request, user_id: str):
        space_id = _space_id(request.space_id)
        if not space_id:
            raise Refused(Code.INVALID_ARGUMENT, "Invalid space.")

        try:
            doc_spaces.clear(user_id, space_id)
        except Exception as error:
            raise _index_unreachable("clear a space", error) from None

        return ingest_pb2.ClearSpaceResponse()

    @_call
    def GetDocument(self, request, user_id: str):
        document = repository.get_document(user_id, request.document_id)
        if document is None:
            raise _not_found()
        return _public(document)

    @_stream_call
    def GetFile(self, request, user_id: str):
        document = repository.get_document(user_id, request.document_id)
        if document is None:
            raise _not_found()

        unavailable = Refused(Code.NOT_FOUND, "The original file is not available.")
        if not document["has_original"]:
            raise unavailable

        limits.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        copy = limits.UPLOAD_DIR / f".tmp-{uuid.uuid4().hex}"

        try:
            try:
                file_store.fetch(user_id, document["id"], copy)
            except Exception as error:
                logger.error("Could not read an original: %s", type(error).__name__)
                raise unavailable from None

            with open(copy, "rb") as handle:
                while block := handle.read(1024 * 1024):
                    yield ingest_pb2.FilePiece(chunk=block)
        finally:
            _remove(copy)

    @_call
    def DeleteDocument(self, request, user_id: str):
        document_id = request.document_id

        document = repository.get_document(user_id, document_id)
        if document is None:
            raise _not_found()

        # Same order as deleting a chat: mark, chunks, then the row
        repository.mark_deleting(user_id, document_id)

        try:
            qdrant_docs.delete_document(user_id, document_id)
        except Exception as error:
            logger.error(f"Could not delete chunks of document {document_id}: {type(error).__name__}")
            raise Refused(
                Code.UNAVAILABLE,
                "The search index is not reachable. Try again in a moment.",
            ) from None

        if document["has_original"] or file_store.enabled():
            try:
                file_store.delete(user_id, document_id)
            except Exception as error:
                logger.error(
                    "Could not delete the stored file of document %s: %s",
                    document_id, type(error).__name__,
                )
                raise Refused(
                    Code.UNAVAILABLE,
                    "File storage is not reachable. Try again in a moment.",
                ) from None

        _remove(limits.UPLOAD_DIR / document_id)
        repository.delete_row(document_id)
        logger.info(f"Deleted document {document_id}.")
        return ingest_pb2.DeleteDocumentResponse()

    @_call
    def EraseUser(self, request, user_id: str):
        """Everything of the user, in the order of DeleteDocument: a failure leaves the rows for the next try."""

        documents = repository.mark_user_deleting(user_id)

        try:
            qdrant_docs.delete_user(user_id)
        except Exception as error:
            raise _index_unreachable("erase a user", error) from None

        try:
            file_store.delete_user(user_id)
        except Exception as error:
            logger.error("Could not erase the stored files of a user: %s", type(error).__name__)
            raise Refused(Code.UNAVAILABLE, "File storage is not reachable. Try again in a moment.") from None

        for document_id in documents:
            _remove(limits.UPLOAD_DIR / document_id)
            repository.delete_row(document_id)

        logger.info("Erased a user: %d documents.", len(documents))
        return ingest_pb2.EraseUserResponse()
