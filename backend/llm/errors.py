"""What a failed model call is called on the wire (see llm.proto).

Only codes and numbers travel: never the text of an error from the model, which can echo the prompt.
"""

import grpc

from common import resilience

_FIXED = {
    "refused": (grpc.StatusCode.UNAVAILABLE, "breaker"),
    "busy": (grpc.StatusCode.RESOURCE_EXHAUSTED, "busy"),
    "timeout": (grpc.StatusCode.DEADLINE_EXCEEDED, "timeout"),
    "connection": (grpc.StatusCode.UNAVAILABLE, "connection"),
}


def describe(error: BaseException) -> tuple[grpc.StatusCode, str]:
    """The gRPC status and short details for a failure of the model call."""

    kind = resilience.kind_of(error)

    if kind in _FIXED:
        return _FIXED[kind]

    status = getattr(error, "status_code", None)
    number = status if isinstance(status, int) and not isinstance(status, bool) else 0
    details = f"http={number}" if number else "error"

    if kind == "rate_limit":
        wait = resilience.retry_after(error)

        return grpc.StatusCode.RESOURCE_EXHAUSTED, details + (f" retry-after={wait:g}" if wait else "")

    if kind == "server":
        return grpc.StatusCode.UNAVAILABLE, details

    if kind == "client":
        # 413 is "too large": the caller sends less. Any other 4xx: the model refused this request.
        code = grpc.StatusCode.RESOURCE_EXHAUSTED if number == 413 else grpc.StatusCode.INVALID_ARGUMENT

        return code, details

    return grpc.StatusCode.INTERNAL, "error"
