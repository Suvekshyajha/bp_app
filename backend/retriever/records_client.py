"""The chat service's only door to journal entries, tracker lists, tracker records,
unit rates and budgets: the records service, through records.proto.

Nothing in this service opens the records database. A call carries the service
token and the request id, has a deadline, is counted by `common.resilience`
(provider "records": a circuit breaker and a limit on calls at once), and
never logs what is in a request or a reply.

Two errors:
  RecordsUnavailable: the service could not be reached, was too slow or too busy,
    or its breaker is open. Nothing was saved or read.
  RecordsError: the service answered "no": .code is the gRPC status (NOT_FOUND,
    INVALID_ARGUMENT, RESOURCE_EXHAUSTED ...).
"""

import logging
import os

import grpc
from dotenv import load_dotenv

import records_pb2_grpc
from common import resilience
from common.log import get_request_id

load_dotenv()

logger = logging.getLogger(__name__)

ADDRESS = os.getenv("RECORDS_SERVICE_ADDRESS", "localhost:50052")
TOKEN = os.getenv("RECORDS_SERVICE_TOKEN") or None
# TLS: RECORDS_TLS_CA is the certificate that signed the records service's own.
# For mutual TLS also set RECORDS_TLS_CLIENT_CERT and RECORDS_TLS_CLIENT_KEY.
TLS_CA = os.getenv("RECORDS_TLS_CA")
TLS_CLIENT_CERT = os.getenv("RECORDS_TLS_CLIENT_CERT")
TLS_CLIENT_KEY = os.getenv("RECORDS_TLS_CLIENT_KEY")
# A distant database needs seconds for even a few queries
TIMEOUT_SECONDS = float(os.getenv("RECORDS_TIMEOUT_SECONDS", "10"))


class RecordsUnavailable(Exception):
    """The records service could not be used just now. Nothing was done."""


class RecordsError(Exception):
    """The records service refused or did not find."""

    def __init__(self, code: grpc.StatusCode, message: str = ""):
        super().__init__(message or code.name)
        self.code = code


_channel: grpc.Channel | None = None
_stub: records_pb2_grpc.RecordsServiceStub | None = None


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _make_channel(address: str) -> grpc.Channel:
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
        return grpc.secure_channel(address, credentials)

    return grpc.insecure_channel(address)


def configure(address: str | None = None, token: str | None = None) -> None:
    """Point the client somewhere else (tests) and drop the open channel."""

    global ADDRESS, TOKEN
    ADDRESS = address or ADDRESS
    TOKEN = token if token is not None else TOKEN
    close()


def close() -> None:
    global _channel, _stub

    if _channel is not None:
        _channel.close()

    _channel = _stub = None


def _service() -> records_pb2_grpc.RecordsServiceStub:
    global _channel, _stub

    if _stub is None:
        _channel = _make_channel(ADDRESS)
        _stub = records_pb2_grpc.RecordsServiceStub(_channel)

    return _stub


def _metadata() -> tuple:
    found = []

    if TOKEN:
        found.append(("authorization", f"Bearer {TOKEN}"))

    request_id = get_request_id()

    if request_id:
        found.append(("x-request-id", request_id))

    return tuple(found)


def call(method: str, request):
    """One call to the records service: the reply, or RecordsUnavailable / RecordsError."""

    refused = None

    try:
        with resilience.provider("records").call_sync(method) as guard:
            try:
                reply = getattr(_service(), method)(request, timeout=TIMEOUT_SECONDS, metadata=_metadata())
            except grpc.RpcError as error:
                code = error.code()

                # The service was not reached, or did not answer in time: these count against it
                if code == grpc.StatusCode.UNAVAILABLE:
                    raise ConnectionError("records unreachable") from None

                if code == grpc.StatusCode.DEADLINE_EXCEEDED:
                    raise TimeoutError("records too slow") from None

                # It answered: it is up. A wrong token or a server fault is still not "no such record"
                guard.status(500 if code in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.INTERNAL, grpc.StatusCode.UNKNOWN) else 404)
                refused = (code, error.details() or "")
            else:
                guard.status(200)
    except (resilience.Unavailable, ConnectionError, TimeoutError) as error:
        logger.warning("Records service not used: %s", type(error).__name__)
        raise RecordsUnavailable(type(error).__name__) from None

    if refused is not None:
        if refused[0] in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.INTERNAL, grpc.StatusCode.UNKNOWN):
            logger.error("Records service refused the call (%s): check RECORDS_SERVICE_TOKEN", refused[0].name)
            raise RecordsUnavailable(refused[0].name)

        raise RecordsError(*refused)

    return reply
