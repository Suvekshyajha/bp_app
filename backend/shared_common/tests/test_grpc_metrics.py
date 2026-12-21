"""The calls a service receives are counted for the metrics page (common.grpc_server.MetricsInterceptor)."""

import asyncio

import grpc
import pytest

from common import grpc_server, resilience

NAME = "records (served)"
SECRET = "a-secret-user-wrote-9f31"


class Details:
    def __init__(self, method):
        self.method = f"/records.v1.RecordsService/{method}"
        self.invocation_metadata = ()


class Context:
    """Just enough of a gRPC context for the interceptor."""

    def __init__(self):
        self._code = None

    def code(self):
        return self._code

    async def abort(self, code, details):
        self._code = code
        raise grpc.aio.AbortError()


@pytest.fixture(autouse=True)
def clean():
    resilience.reset()
    yield
    resilience.reset()


def call(method, behaviour, interceptor=None):
    """Run one unary call through the interceptor. Returns (reply or the error, context)."""

    interceptor = interceptor or grpc_server.MetricsInterceptor(NAME)

    async def continuation(_details):
        return grpc.unary_unary_rpc_method_handler(behaviour)

    async def run():
        handler = await interceptor.intercept_service(continuation, Details(method))
        context = Context()

        try:
            return await handler.unary_unary(types_request(), context), context
        except BaseException as error:  # noqa: BLE001
            return error, context

    return asyncio.run(run())


def types_request():
    class Request:
        user_id = SECRET  # must never reach the numbers

    return Request()


def ops():
    return resilience.snapshot()["providers"][NAME]["ops"]


def test_a_good_call_is_counted_once_under_its_method():
    async def fine(request, context):
        return "reply"

    reply, _ = call("SaveRecord", fine)

    assert reply == "reply"
    assert ops()["SaveRecord"]["calls"] == 1 and ops()["SaveRecord"]["outcomes"] == {"ok": 1}


@pytest.mark.parametrize("code,kind", [
    (grpc.StatusCode.NOT_FOUND, "client"),
    (grpc.StatusCode.INVALID_ARGUMENT, "client"),
    (grpc.StatusCode.UNAUTHENTICATED, "client"),
    (grpc.StatusCode.RESOURCE_EXHAUSTED, "rate_limit"),
    (grpc.StatusCode.INTERNAL, "server"),
])
def test_a_refusal_is_counted_by_what_it_means(code, kind):
    async def refuse(request, context):
        await context.abort(code, "no")

    call("GetRecord", refuse)

    assert ops()["GetRecord"]["outcomes"] == {kind: 1}


def test_a_crash_is_counted_as_a_server_error_and_still_raised():
    async def crash(request, context):
        raise RuntimeError("boom")

    error, _ = call("ListRecords", crash)

    assert isinstance(error, RuntimeError)
    assert ops()["ListRecords"]["outcomes"] == {"server": 1}


def test_each_method_is_counted_on_its_own():
    async def fine(request, context):
        return 1

    interceptor = grpc_server.MetricsInterceptor(NAME)
    for method in ("SaveRecord", "SaveRecord", "ListRecords"):
        call(method, fine, interceptor)

    assert {op: stats["calls"] for op, stats in ops().items()} == {"SaveRecord": 2, "ListRecords": 1}


def test_counting_never_limits_or_opens_a_breaker():
    served = resilience.served(NAME)

    for _ in range(50):
        served.record("SaveRecord", "server", 0.01)

    snapshot = resilience.snapshot()["providers"][NAME]

    assert snapshot["limit"] == 0 and snapshot["in_flight"] == 0
    assert snapshot["breaker"]["state"] == "closed"


def test_nothing_a_user_sent_reaches_the_numbers():
    async def fine(request, context):
        return "reply"

    call("SaveRecord", fine)

    assert SECRET not in str(resilience.snapshot())


def test_the_interceptor_is_first_and_only_added_when_named():
    assert grpc_server.server_interceptors("token")[0].__class__ is grpc_server.CallLogInterceptor

    named = grpc_server.server_interceptors("token", count_as=NAME)

    assert [type(item) for item in named] == [
        grpc_server.MetricsInterceptor, grpc_server.CallLogInterceptor, grpc_server.ServiceTokenInterceptor,
    ]
