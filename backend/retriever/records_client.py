"""The chat service's only door to journal entries, tracker lists, tracker records,
unit rates and budgets: the records service, through records.proto.

This service has NO path to the records service. Every call goes down the relay the orchestrator
holds open (`relay_hub`, relay.proto) with the ticket of the request being served; the orchestrator
checks the ticket, sets the user from it (whatever user id this code puts in a request is replaced)
and calls the records service. Without a ticket, or while the orchestrator is not connected, nothing
can be reached.

Nothing in this service opens the records database. A call is counted by `common.resilience`
(provider "records") and never logs what is in a request or a reply.

Two errors:
  RecordsUnavailable: the service could not be reached, was too slow or too busy, there is no relay
    or ticket, or its breaker is open. Nothing was saved or read.
  RecordsError: the service answered "no": .code is the gRPC status (NOT_FOUND,
    INVALID_ARGUMENT, RESOURCE_EXHAUSTED ...).
"""

import asyncio
import logging

import grpc

import records_pb2
import relay_hub
from common import resilience

logger = logging.getLogger(__name__)

_SERVICE = records_pb2.DESCRIPTOR.services_by_name["RecordsService"]
_REPLY_TYPES = {method.name: method.output_type._concrete_class for method in _SERVICE.methods}
_CODES = {code.value[0]: code for code in grpc.StatusCode}

# The orchestrator and the records service both answer inside this; the relay adds a little
TIMEOUT_SECONDS = 12.0


class RecordsUnavailable(Exception):
    """The records service could not be used just now. Nothing was done."""


class RecordsError(Exception):
    """The records service refused or did not find."""

    def __init__(self, code: grpc.StatusCode, message: str = ""):
        super().__init__(message or code.name)
        self.code = code


# Codes that mean "the service is not usable", not "no such record"
_DOWN = (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED)
_FAULT = (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.INTERNAL, grpc.StatusCode.UNKNOWN,
          grpc.StatusCode.PERMISSION_DENIED)


def _not_on_the_loop() -> None:
    """A blocking call on the event loop's own thread would wait for an answer the loop must carry."""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return

    raise RuntimeError("records_client.call blocks: run it with asyncio.to_thread")


def call(method: str, request):
    """One call to the records service: the reply, or RecordsUnavailable / RecordsError."""

    _not_on_the_loop()

    refused = None
    reply_bytes = b""

    try:
        with resilience.provider("records").call_sync(method) as guard:
            try:
                answer = relay_hub.hub.call_sync(method, request.SerializeToString(), timeout=TIMEOUT_SECONDS)
            except relay_hub.RelayUnavailable:
                raise ConnectionError("records relay unavailable") from None
            except relay_hub.RelayTimeout:
                raise TimeoutError("records too slow") from None

            code = _CODES.get(answer.code, grpc.StatusCode.UNKNOWN)

            if code in _DOWN:
                raise (TimeoutError if code == grpc.StatusCode.DEADLINE_EXCEEDED else ConnectionError)("records not used")

            if code == grpc.StatusCode.OK:
                guard.status(200)
                reply_bytes = answer.reply
            else:
                # It answered: it is up. A wrong token, a ticket refused or a server fault is still not "no such record"
                guard.status(500 if code in _FAULT else 404)
                refused = (code, answer.details)
    except (resilience.Unavailable, ConnectionError, TimeoutError) as error:
        logger.warning("Records service not used: %s", type(error).__name__)
        raise RecordsUnavailable(type(error).__name__) from None

    if refused is not None:
        if refused[0] in _FAULT:
            logger.error("Records service refused the call (%s)", refused[0].name)
            raise RecordsUnavailable(refused[0].name)

        raise RecordsError(*refused)

    return _REPLY_TYPES[method].FromString(reply_bytes)
