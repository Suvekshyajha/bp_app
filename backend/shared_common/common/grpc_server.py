"""What every gRPC service here shares to protect its port.

CallLogInterceptor: continues the caller's trace and logs each refused or
failed call once (the method, the status code and the user, never any text).
ServiceTokenInterceptor: refuses every call without the shared secret.
add_port: TLS (and mTLS when a client CA is given) or a plain port that is
allowed only on this machine, with a warning anywhere else.
"""

import hmac
import logging
import time

import grpc

from common import resilience
from common.log import set_request_id

logger = logging.getLogger(__name__)


class CallLogInterceptor(grpc.aio.ServerInterceptor):
    """Continues the caller's trace and logs every refused or failed call once.

    The request id arrives in the gRPC metadata. Servicers abort without
    logging; this writes one line with the method, status code, user and
    the message the caller gets (never the question or any stored text).
    """

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        method = handler_call_details.method.rsplit("/", 1)[-1]
        request_id = dict(handler_call_details.invocation_metadata or ()).get("x-request-id")

        def failed(request, context, error):
            if isinstance(error, grpc.aio.AbortError):
                logger.warning(
                    "%s refused: %s user=%s detail=%s",
                    method, context.code().name if context.code() else "-",
                    getattr(request, "user_id", "") or "-", context.details() or "",
                )
            else:
                logger.exception("%s failed: user=%s", method, getattr(request, "user_id", "") or "-")

        if handler.unary_unary:
            inner = handler.unary_unary

            async def unary_unary(request, context):
                set_request_id(request_id)
                try:
                    return await inner(request, context)
                except Exception as error:
                    failed(request, context, error)
                    raise

            return grpc.unary_unary_rpc_method_handler(
                unary_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        if handler.unary_stream:
            inner = handler.unary_stream

            async def unary_stream(request, context):
                set_request_id(request_id)
                try:
                    async for response in inner(request, context):
                        yield response
                except Exception as error:
                    failed(request, context, error)
                    raise

            return grpc.unary_stream_rpc_method_handler(
                unary_stream,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        return handler


# What a gRPC status means for the counts (the same names the metrics page uses for outside calls)
_KIND_OF_CODE = {
    grpc.StatusCode.OK: "ok",
    grpc.StatusCode.CANCELLED: "cancelled",
    grpc.StatusCode.DEADLINE_EXCEEDED: "timeout",
    grpc.StatusCode.UNAVAILABLE: "connection",
    grpc.StatusCode.RESOURCE_EXHAUSTED: "rate_limit",
    grpc.StatusCode.INVALID_ARGUMENT: "client",
    grpc.StatusCode.NOT_FOUND: "client",
    grpc.StatusCode.ALREADY_EXISTS: "client",
    grpc.StatusCode.FAILED_PRECONDITION: "client",
    grpc.StatusCode.OUT_OF_RANGE: "client",
    grpc.StatusCode.PERMISSION_DENIED: "client",
    grpc.StatusCode.UNAUTHENTICATED: "client",
}


def kind_of_code(code: grpc.StatusCode | None) -> str:
    """How a reply is counted: a refusal by the caller's own mistake is "client" ("rejected"), a fault of this
    service is "server"."""

    return _KIND_OF_CODE.get(code, "server") if code is not None else "ok"


class MetricsInterceptor(grpc.aio.ServerInterceptor):
    """Counts every call this service receives, by method and outcome, for the metrics page.

    Only the method name, the status and the time are kept: never the request, the user or any text.
    Put it first, so a call refused for a wrong token is counted too.
    """

    def __init__(self, name: str):
        self._provider = resilience.served(name)

    def _count(self, method: str, started: float, context, error: BaseException | None) -> None:
        if isinstance(error, grpc.aio.AbortError):
            kind = kind_of_code(context.code())
        elif error is not None:
            kind = "server"
        else:
            kind = kind_of_code(context.code())

        self._provider.record(method, kind, time.monotonic() - started)

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        method = handler_call_details.method.rsplit("/", 1)[-1]

        if handler.unary_unary:
            inner = handler.unary_unary

            async def unary_unary(request, context):
                started, failure = time.monotonic(), None
                try:
                    return await inner(request, context)
                except BaseException as error:
                    failure = error
                    raise
                finally:
                    self._count(method, started, context, failure)

            return grpc.unary_unary_rpc_method_handler(
                unary_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        if handler.unary_stream:
            inner = handler.unary_stream

            async def unary_stream(request, context):
                started, failure = time.monotonic(), None
                try:
                    async for response in inner(request, context):
                        yield response
                except BaseException as error:
                    failure = error
                    raise
                finally:
                    self._count(method, started, context, failure)

            return grpc.unary_stream_rpc_method_handler(
                unary_stream,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        return handler


class ServiceTokenInterceptor(grpc.aio.ServerInterceptor):
    """Rejects every call that does not carry the shared secret.

    The secret travels in the `authorization` metadata ("Bearer <token>"),
    so it must go over TLS or a private network.
    """

    def __init__(self, token: str):
        self._expected = f"Bearer {token}".encode()

        async def deny(request, context):
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED,
                "Missing or wrong service token.",
            )

        self._deny = grpc.unary_unary_rpc_method_handler(deny)

    async def intercept_service(self, continuation, handler_call_details):
        metadata = dict(handler_call_details.invocation_metadata or ())
        given = metadata.get("authorization", "")

        if isinstance(given, str):
            given = given.encode()

        if not hmac.compare_digest(given, self._expected):
            return self._deny

        return await continuation(handler_call_details)


def server_interceptors(token: str | None, count_as: str | None = None) -> list:
    """Counting first when `count_as` names this service on the metrics page (for example "records (served)"),
    then logging, so both also see the calls the token check refuses. No token only with
    CHAT_ALLOW_NO_AUTH, for local development."""

    interceptors = [MetricsInterceptor(count_as)] if count_as else []
    interceptors.append(CallLogInterceptor())
    if token:
        interceptors.append(ServiceTokenInterceptor(token))
    return interceptors


def read_file(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def add_port(
    server: grpc.aio.Server, host: str, port: int,
    tls_cert: str | None, tls_key: str | None, tls_client_ca: str | None, prefix: str,
) -> None:
    """Listen on host:port. `prefix` ("CHAT", "RECORDS") only names the settings in messages."""

    address = f"{host}:{port}"

    if tls_cert and tls_key:
        credentials = grpc.ssl_server_credentials(
            [(read_file(tls_key), read_file(tls_cert))],
            root_certificates=read_file(tls_client_ca) if tls_client_ca else None,
            require_client_auth=bool(tls_client_ca),
        )
        server.add_secure_port(address, credentials)
        logger.info("Listening on %s with TLS%s", address, " (mTLS)" if tls_client_ca else "")
        return

    if tls_cert or tls_key:
        raise RuntimeError(f"Set both {prefix}_TLS_CERT and {prefix}_TLS_KEY, or neither.")

    server.add_insecure_port(address)
    logger.warning("Listening on %s WITHOUT TLS", address)

    if host not in ("127.0.0.1", "localhost", "::1"):
        logger.warning(
            "This port is open to the network without encryption. "
            f"Use TLS ({prefix}_TLS_CERT / {prefix}_TLS_KEY) or a private network."
        )
