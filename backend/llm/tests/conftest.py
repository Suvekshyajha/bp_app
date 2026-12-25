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


class FakeModel:
    """Stands in for a guarded Groq client: records every call and answers from `reply` or raises it."""

    def __init__(self, reply=None):
        from types import SimpleNamespace

        self.calls = []
        self.reply = reply
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **arguments):
        self.calls.append(arguments)

        if isinstance(self.reply, BaseException):
            raise self.reply

        return self.reply


class FakeStream:
    """What `create(stream=True)` returns: pieces, then maybe a failure, or a wait that never ends."""

    def __init__(self, *pieces, fail=None, hang=False):
        self.pieces, self.fail, self.hang, self.closed = list(pieces), fail, hang, False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.pieces:
            return self.pieces.pop(0)

        if self.hang:
            import asyncio

            await asyncio.Event().wait()

        if self.fail:
            raise self.fail

        raise StopAsyncIteration

    async def close(self):
        self.closed = True


def piece(text="", model="m-used", prompt=None, completion=None, choices=True):
    from types import SimpleNamespace

    spent = SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion) if prompt is not None else None
    delta = [SimpleNamespace(delta=SimpleNamespace(content=text))] if choices else []

    return SimpleNamespace(model=model, choices=delta, x_groq=SimpleNamespace(usage=spent))


def answer(text="hi", model="m-used", prompt=3, completion=4, usage=True):
    from types import SimpleNamespace

    spent = SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion) if usage else None

    return SimpleNamespace(
        model=model, usage=spent, choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
    )


@pytest.fixture
def models(monkeypatch):
    """The clients, faked: models.main / .care / .reader / .study."""

    from types import SimpleNamespace

    import clients

    fake = SimpleNamespace(main=FakeModel(answer()), care=FakeModel(answer("care")), reader=FakeModel(answer("read")), study=FakeModel(answer("study")))
    monkeypatch.setattr(clients, "_built", fake)

    return fake
