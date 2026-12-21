"""The skeleton: it starts, it demands the token, and it refuses to start without one."""

import grpc
import pytest

import llm_pb2
from common.service_auth import require_service_token


def meta(token):
    return (("authorization", f"Bearer {token}"),)


async def status_of(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


@pytest.mark.asyncio
async def test_a_call_without_the_token_is_refused(stub):
    client, _ = stub

    assert await status_of(client.Complete(llm_pb2.CompleteRequest(model="m"))) == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_a_wrong_token_is_refused_on_the_stream_too(stub):
    client, _ = stub

    async def read():
        async for _ in client.Stream(llm_pb2.CompleteRequest(model="m"), metadata=meta("nope")):
            pass

    assert await status_of(read()) == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_the_right_token_reaches_the_servicer(stub):
    client, token = stub

    # An empty request is refused by the servicer itself, which proves the call got past the token check
    assert await status_of(client.Complete(llm_pb2.CompleteRequest(model="m"), metadata=meta(token))) == grpc.StatusCode.INVALID_ARGUMENT


def test_it_will_not_start_without_a_token_on_a_public_address():
    with pytest.raises(RuntimeError):
        require_service_token(None, False, "0.0.0.0", name="LLM_SERVICE_TOKEN")
