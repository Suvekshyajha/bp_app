"""Test setup for the LLM service. No real key and no network: model calls are faked in each test."""

import os

os.environ.pop("APP_ENV", None)

import grpc  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

import llm_pb2_grpc  # noqa: E402
from main import build_server  # noqa: E402

TOKEN = "llm-test-token-0123456789"


@pytest_asyncio.fixture
async def stub():
    """A client for a real server on a local port, with the token on."""

    server = build_server(TOKEN)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    yield llm_pb2_grpc.LlmServiceStub(channel), TOKEN
    await channel.close()
    await server.stop(None)


@pytest.fixture(autouse=True)
def fresh_resilience():
    """Breakers and limits never leak from one test to the next."""

    from common import resilience

    resilience.reset()
    yield
    resilience.reset()
