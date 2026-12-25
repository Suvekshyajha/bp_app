"""The retriever's real client against this real service (the model faked): the two ends fit together."""

import asyncio
import importlib.util
import pathlib

import grpc
import pytest
import pytest_asyncio

import llm_pb2
from conftest import FakeStream, answer, piece
from main import build_server

TOKEN = "end-to-end-token-0123456789"
MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]


def load_client():
    path = pathlib.Path(__file__).resolve().parents[2] / "retriever" / "llm_client.py"
    spec = importlib.util.spec_from_file_location("retriever_llm_client", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


@pytest_asyncio.fixture
async def client():
    module = load_client()
    server = build_server(TOKEN)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    module.configure(f"127.0.0.1:{port}", TOKEN)

    yield module

    await server.stop(None)


@pytest.mark.asyncio
async def test_a_whole_reply_round_trips(client, models):
    models.main.reply = answer("Hello", model="m-used", prompt=3, completion=4)

    reply = await client.main.chat.completions.create(model="m", messages=MESSAGES, temperature=0, reasoning_effort="low")

    assert (reply.choices[0].message.content, reply.model) == ("Hello", "m-used")
    assert (reply.usage.prompt_tokens, reply.usage.completion_tokens) == (3, 4)
    assert models.main.calls == [{
        "model": "m", "messages": MESSAGES, "temperature": 0.0, "reasoning_effort": "low",
    }]


@pytest.mark.asyncio
async def test_each_key_reaches_its_own_model_client(client, models):
    await client.care.chat.completions.create(model="m", messages=MESSAGES)
    await client.reader.chat.completions.create(model="m", messages=MESSAGES)
    await client.study.chat.completions.create(model="m", messages=MESSAGES)

    assert [len(model.calls) for model in (models.main, models.care, models.reader, models.study)] == [0, 1, 1, 1]


@pytest.mark.asyncio
async def test_a_stream_round_trips_and_a_dropped_stream_frees_the_model_call(client, models):
    models.main.reply = FakeStream(piece("Hel"), piece("lo"), piece("", prompt=5, completion=2))

    stream = await client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)
    pieces = [p async for p in stream]

    assert "".join(p.choices[0].delta.content for p in pieces) == "Hello"
    assert pieces[-1].x_groq.usage.completion_tokens == 2

    hanging = FakeStream(piece("a"), hang=True)
    models.main.reply = hanging
    stream = await client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)
    await stream.__anext__()
    await stream.close()

    for _ in range(100):
        if hanging.closed:
            break

        await asyncio.sleep(0.02)

    assert hanging.closed


class Limit(Exception):
    status_code = 429


class TooLarge(Exception):
    status_code = 413


@pytest.mark.asyncio
async def test_a_limit_and_a_too_large_request_keep_their_status_numbers(client, models):
    models.main.reply = Limit()

    with pytest.raises(client.LLMStatusError) as limit:
        await client.main.chat.completions.create(model="m", messages=MESSAGES)

    models.main.reply = TooLarge()

    with pytest.raises(client.LLMStatusError) as large:
        await client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)

    assert (limit.value.status_code, large.value.status_code) == (429, 413)


@pytest.mark.asyncio
async def test_a_wrong_token_is_an_error_the_caller_can_see(client, models):
    client.configure(token="not-the-token")

    with pytest.raises(client.LLMError):
        await client.main.chat.completions.create(model="m", messages=MESSAGES)

    assert models.main.calls == []
