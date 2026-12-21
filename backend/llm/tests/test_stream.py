"""Stream: pieces in order, the slot given back however it ends, and the same failure names as Complete."""

import asyncio
import logging

import grpc
import pytest

import llm_pb2
from common import usage
from conftest import FakeStream, piece


def meta(token):
    return (("authorization", f"Bearer {token}"),)


def ask(text="hello", **more):
    return llm_pb2.CompleteRequest(model="m", messages=[llm_pb2.Message(role="user", content=text)], **more)


async def read(client, token, request=None):
    return [chunk async for chunk in client.Stream(request or ask(), metadata=meta(token))]


@pytest.mark.asyncio
async def test_the_pieces_come_in_order_and_the_last_carries_the_tokens(stub, models):
    client, token = stub
    stream = FakeStream(piece("Hel"), piece("lo"), piece("", prompt=5, completion=2))
    models.main.reply = stream

    chunks = await read(client, token)

    assert [c.text for c in chunks] == ["Hel", "lo", ""]
    assert [c.HasField("usage") for c in chunks] == [False, False, True]
    assert (chunks[-1].usage.prompt_tokens, chunks[-1].usage.completion_tokens) == (5, 2)
    assert chunks[0].model == "m-used"
    assert stream.closed


@pytest.mark.asyncio
async def test_the_call_is_made_with_stream_on_and_the_given_fields(stub, models):
    client, token = stub
    models.main.reply = FakeStream()

    await read(client, token, ask(temperature=0.3, reasoning_effort="low", key=llm_pb2.KEY_MAIN))

    assert models.main.calls[0]["stream"] is True
    assert (models.main.calls[0]["temperature"], models.main.calls[0]["reasoning_effort"]) == (0.3, "low")


@pytest.mark.asyncio
async def test_pieces_with_no_text_and_no_tokens_are_not_sent(stub, models):
    client, token = stub
    models.main.reply = FakeStream(piece(""), piece("", choices=False), piece("a"))

    assert [c.text for c in await read(client, token)] == ["a"]


@pytest.mark.asyncio
async def test_a_failure_before_the_first_piece_has_the_name_it_has_in_complete(stub, models):
    client, token = stub

    class Limit(Exception):
        status_code = 429

    models.main.reply = Limit()

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await read(client, token)

    assert (error.value.code(), error.value.details()) == (grpc.StatusCode.RESOURCE_EXHAUSTED, "http=429")


@pytest.mark.asyncio
async def test_a_failure_halfway_gives_the_pieces_sent_then_the_error_and_closes_the_stream(stub, models):
    client, token = stub
    stream = FakeStream(piece("a"), piece("b"), fail=ConnectionError("cut"))
    models.main.reply = stream
    got = []

    with pytest.raises(grpc.aio.AioRpcError) as error:
        async for chunk in client.Stream(ask(), metadata=meta(token)):
            got.append(chunk.text)

    assert got == ["a", "b"] and error.value.code() == grpc.StatusCode.UNAVAILABLE
    assert stream.closed


@pytest.mark.asyncio
async def test_a_caller_that_goes_away_frees_the_upstream_stream(stub, models):
    client, token = stub
    stream = FakeStream(piece("a"), hang=True)
    models.main.reply = stream

    call = client.Stream(ask(), metadata=meta(token))
    assert (await call.read()).text == "a"
    call.cancel()

    for _ in range(50):
        if stream.closed:
            break

        await asyncio.sleep(0.02)

    assert stream.closed


@pytest.mark.asyncio
async def test_tokens_are_counted_once_under_the_step_label(stub, models):
    client, token = stub
    usage._totals.clear()
    models.main.reply = FakeStream(piece("x"), piece("", prompt=5, completion=2))

    await read(client, token, ask(step="answer"))

    assert usage.totals() == {("answer", "m-used"): {"calls": 1, "prompt": 5, "completion": 2}}


@pytest.mark.asyncio
async def test_the_text_of_a_stream_is_never_logged(stub, models, caplog):
    client, token = stub
    caplog.set_level(logging.DEBUG)
    models.main.reply = FakeStream(piece("SECRET-PIECE"), fail=RuntimeError("SECRET-ERROR"))

    with pytest.raises(grpc.aio.AioRpcError):
        await read(client, token, ask("SECRET-PROMPT"))

    assert "SECRET" not in caplog.text


@pytest.mark.asyncio
async def test_with_the_real_guard_a_cancelled_stream_gives_its_slot_back(stub, monkeypatch):
    from types import SimpleNamespace

    import clients
    import groq_guard
    from common import resilience

    inner_stream = FakeStream(piece("a"), hang=True)

    async def create(**arguments):
        return inner_stream

    inner = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    guarded = groq_guard.wrap(inner)
    monkeypatch.setattr(clients, "_built", SimpleNamespace(main=guarded, care=None, reader=None))
    client, token = stub

    call = client.Stream(ask(), metadata=meta(token))
    await call.read()
    assert resilience.provider("groq").in_flight == 1

    call.cancel()

    for _ in range(50):
        if resilience.provider("groq").in_flight == 0:
            break

        await asyncio.sleep(0.02)

    assert resilience.provider("groq").in_flight == 0 and inner_stream.closed
