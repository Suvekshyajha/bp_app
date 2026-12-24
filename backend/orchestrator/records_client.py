"""The orchestrator's door to the records service: the only process that is allowed to call it.

The relay worker passes in what the retriever asked for (a method name and request bytes) and the user
the TICKET names. This module sets that user on the request (whatever the retriever put there is
overwritten), calls records with the service token, and gives back a status code, reply bytes and a
short reason. The call is counted by `common.resilience` as provider "records" (a limit on calls at
once and a circuit breaker), and nothing in a request or reply is ever logged.

Codes it gives back: the records service's own (NOT_FOUND, INVALID_ARGUMENT, ...), and for a service
that could not be used UNAVAILABLE ("unreachable", "breaker", "busy") or DEADLINE_EXCEEDED ("timeout").
"""

import logging
import os

import grpc
from dotenv import load_dotenv

import records_pb2
from common import resilience
from common.log import get_request_id

load_dotenv()

logger = logging.getLogger(__name__)

ADDRESS = os.getenv("RECORDS_SERVICE_ADDRESS", "localhost:50052")
TOKEN = os.getenv("RECORDS_SERVICE_TOKEN") or None
TLS_CA = os.getenv("RECORDS_TLS_CA")
TLS_CLIENT_CERT = os.getenv("RECORDS_TLS_CLIENT_CERT")
TLS_CLIENT_KEY = os.getenv("RECORDS_TLS_CLIENT_KEY")
TIMEOUT_SECONDS = float(os.getenv("RECORDS_TIMEOUT_SECONDS", "10"))

_SERVICE = records_pb2.DESCRIPTOR.services_by_name["RecordsService"]
_PATH = "/" + _SERVICE.full_name + "/"
_METHODS = {method.name: method.input_type._concrete_class for method in _SERVICE.methods}
_REPLIES = {method.name: method.output_type._concrete_class for method in _SERVICE.methods}


class RecordsRefused(Exception):
    """The records service was reached and said no (not found, invalid, over a limit...). `code` is a
    grpc.StatusCode; `details` is the service's own short, fixed text."""

    def __init__(self, code, details=""):
        super().__init__(details)
        self.code = code
        self.details = details


class RecordsDown(Exception):
    """The records service could not be used just now (unreachable, too slow, refused by the breaker)."""

_channel: grpc.aio.Channel | None = None
_calls: dict = {}


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _make_channel() -> grpc.aio.Channel:
    # Half a client certificate would silently turn mutual TLS off: refuse
    if bool(TLS_CLIENT_CERT) != bool(TLS_CLIENT_KEY):
        raise RuntimeError("Set both RECORDS_TLS_CLIENT_CERT and RECORDS_TLS_CLIENT_KEY, or neither.")

    if TLS_CA:
        client = TLS_CLIENT_CERT and TLS_CLIENT_KEY
        credentials = grpc.ssl_channel_credentials(
            root_certificates=_read(TLS_CA),
            private_key=_read(TLS_CLIENT_KEY) if client else None,
            certificate_chain=_read(TLS_CLIENT_CERT) if client else None,
        )
        return grpc.aio.secure_channel(ADDRESS, credentials)

    return grpc.aio.insecure_channel(ADDRESS)


def configure(address: str | None = None, token: str | None = None) -> None:
    """Point the client somewhere else (tests). The open channel is dropped on the next close()."""

    global ADDRESS, TOKEN
    ADDRESS = address or ADDRESS
    TOKEN = token if token is not None else TOKEN


async def close() -> None:
    global _channel

    if _channel is not None:
        await _channel.close()

    _channel = None
    _calls.clear()


def _caller(method: str):
    global _channel

    if _channel is None:
        _channel = _make_channel()

    if method not in _calls:
        _calls[method] = _channel.unary_unary(_PATH + method)  # bytes in, bytes out

    return _calls[method]


def _metadata() -> tuple:
    found = []

    if TOKEN:
        found.append(("authorization", f"Bearer {TOKEN}"))

    request_id = get_request_id()

    if request_id:
        found.append(("x-request-id", request_id))

    return tuple(found)


def _bound_to(method: str, request_bytes: bytes, user_id: str) -> bytes | None:
    """The request with the ticket's user on it, or None when the method is unknown or the bytes are bad."""

    kind = _METHODS.get(method)

    if kind is None:
        return None

    message = kind()

    try:
        message.ParseFromString(request_bytes)
    except Exception:
        return None

    # Every records request names its user at the top level (Health has none): overwrite it, never trust it
    if "user_id" in kind.DESCRIPTOR.fields_by_name:
        message.user_id = user_id

    return message.SerializeToString()


async def call(method: str, request_bytes: bytes, user_id: str) -> tuple[int, bytes, str]:
    """(status code number, reply bytes, short reason). Never raises for a service that is down or says no."""

    bound = _bound_to(method, request_bytes, user_id)

    if bound is None:
        return grpc.StatusCode.INVALID_ARGUMENT.value[0], b"", "method or request"

    code, details, reply = None, "", b""

    try:
        async with resilience.provider("records").call(method) as guard:
            try:
                reply = await _caller(method)(bound, timeout=TIMEOUT_SECONDS, metadata=_metadata())
            except grpc.aio.AioRpcError as error:
                code = error.code()

                # The service was not reached, or did not answer in time: these count against it
                if code == grpc.StatusCode.UNAVAILABLE:
                    raise ConnectionError("unreachable") from None

                if code == grpc.StatusCode.DEADLINE_EXCEEDED:
                    raise TimeoutError("timeout") from None

                # It answered, so it is up. Its own faults are not "no such record" but still not an outage
                guard.status(500 if code in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.INTERNAL, grpc.StatusCode.UNKNOWN) else 404)
                details = error.details() or ""
            else:
                guard.status(200)
    except resilience.Unavailable as error:
        kind = "busy" if isinstance(error, resilience.ProviderBusy) else "breaker"
        return grpc.StatusCode.UNAVAILABLE.value[0], b"", kind
    except ConnectionError:
        logger.warning("Records service not reachable")
        return grpc.StatusCode.UNAVAILABLE.value[0], b"", "unreachable"
    except TimeoutError:
        logger.warning("Records service too slow")
        return grpc.StatusCode.DEADLINE_EXCEEDED.value[0], b"", "timeout"

    if code is not None:
        if code in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.INTERNAL, grpc.StatusCode.UNKNOWN):
            logger.error("Records service refused the call (%s): check RECORDS_SERVICE_TOKEN", code.name)

        return code.value[0], b"", details

    return 0, reply, ""


async def ask(method: str, message, user_id: str):
    """Call the records service for the orchestrator's own routes (the study page): `message` is a records
    request, the user is set on it here, and the reply message comes back. Raises RecordsRefused when the
    service says no and RecordsDown when it cannot be used."""

    code, reply, details = await call(method, message.SerializeToString(), user_id)

    if code == 0:
        found = _REPLIES[method]()
        found.ParseFromString(reply)

        return found

    if code in (grpc.StatusCode.UNAVAILABLE.value[0], grpc.StatusCode.DEADLINE_EXCEEDED.value[0]):
        raise RecordsDown(details or "unavailable")

    raise RecordsRefused(next(status for status in grpc.StatusCode if status.value[0] == code), details)
