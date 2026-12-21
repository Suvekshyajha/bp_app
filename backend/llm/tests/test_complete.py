"""Complete: the call the model gets, the reply that comes back, and what each failure is called."""

import logging

import grpc
import pytest

import llm_pb2
from common import resilience, usage
from conftest import FakeModel, answer


def meta(token):
    return (("authorization", f"Bearer {token}"),)


def ask(model="m", text="hello", **more):
    return llm_pb2.CompleteRequest(model=model, messages=[llm_pb2.Message(role="user", content=text)], **more)


async def failure_of(client, token, request):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await client.Complete(request, metadata=meta(token))

    return error.value.code(), error.value.details()


@pytest.mark.asyncio
async def test_a_call_sends_only_what_was_given(stub, models):
    client, token = stub

    await client.Complete(ask(), metadata=meta(token))

    assert models.main.calls == [{"model": "m", "messages": [{"role": "user", "content": "hello"}]}]


@pytest.mark.asyncio
async def test_every_given_field_reaches_the_model(stub, models):
    client, token = stub

    await client.Complete(ask(temperature=0.0, reasoning_effort="low", timeout_seconds=7.5), metadata=meta(token))

    assert models.main.calls[0]["temperature"] == 0.0
    assert models.main.calls[0]["reasoning_effort"] == "low"
    assert models.main.calls[0]["timeout"] == 7.5


@pytest.mark.asyncio
@pytest.mark.parametrize("key, who", [(llm_pb2.KEY_MAIN, "main"), (llm_pb2.KEY_CARE, "care"), (llm_pb2.KEY_READER, "reader")])
async def test_the_key_chooses_the_client(stub, models, key, who):
    client, token = stub

    reply = await client.Complete(ask(key=key), metadata=meta(token))

    assert [len(getattr(models, name).calls) for name in ("main", "care", "reader")] == [1 if name == who else 0 for name in ("main", "care", "reader")]
    assert reply.text == {"main": "hi", "care": "care", "reader": "read"}[who]


@pytest.mark.asyncio
async def test_the_reply_has_text_the_model_that_answered_and_the_tokens(stub, models):
    client, token = stub

    reply = await client.Complete(ask(), metadata=meta(token))

    assert (reply.text, reply.model) == ("hi", "m-used")
    assert reply.HasField("usage") and (reply.usage.prompt_tokens, reply.usage.completion_tokens) == (3, 4)


@pytest.mark.asyncio
async def test_a_reply_with_no_usage_and_no_text_is_still_a_reply(stub, models):
    client, token = stub
    models.main.reply = answer(text=None, usage=False)

    reply = await client.Complete(ask(), metadata=meta(token))

    assert reply.text == "" and not reply.HasField("usage")


@pytest.mark.asyncio
async def test_tokens_are_counted_under_the_step_label_or_the_key(stub, models):
    client, token = stub
    usage._totals.clear()

    await client.Complete(ask(step="rewrite"), metadata=meta(token))
    await client.Complete(ask(key=llm_pb2.KEY_CARE), metadata=meta(token))

    assert {step for step, _ in usage.totals()} == {"rewrite", "care"}


@pytest.mark.asyncio
async def test_a_request_without_a_model_or_messages_is_refused_before_any_call(stub, models):
    client, token = stub

    assert (await failure_of(client, token, llm_pb2.CompleteRequest(messages=[llm_pb2.Message(role="user", content="x")])))[0] == grpc.StatusCode.INVALID_ARGUMENT
    assert (await failure_of(client, token, llm_pb2.CompleteRequest(model="m")))[0] == grpc.StatusCode.INVALID_ARGUMENT
    assert models.main.calls == []


class Status(Exception):
    def __init__(self, status, retry_after=None):
        super().__init__("upstream words that must never travel")
        self.status_code = status
        self.response = type("R", (), {"headers": {"retry-after": str(retry_after)}})() if retry_after else None


@pytest.mark.asyncio
@pytest.mark.parametrize("error, code, details", [
    (Status(429), grpc.StatusCode.RESOURCE_EXHAUSTED, "http=429"),
    (Status(429, retry_after=12), grpc.StatusCode.RESOURCE_EXHAUSTED, "http=429 retry-after=12"),
    (Status(413), grpc.StatusCode.RESOURCE_EXHAUSTED, "http=413"),
    (Status(400), grpc.StatusCode.INVALID_ARGUMENT, "http=400"),
    (Status(401), grpc.StatusCode.INVALID_ARGUMENT, "http=401"),
    (Status(500), grpc.StatusCode.UNAVAILABLE, "http=500"),
    (Status(503), grpc.StatusCode.UNAVAILABLE, "http=503"),
    (TimeoutError("slow"), grpc.StatusCode.DEADLINE_EXCEEDED, "timeout"),
    (ConnectionError("down"), grpc.StatusCode.UNAVAILABLE, "connection"),
    (resilience.CircuitOpen("groq", "open"), grpc.StatusCode.UNAVAILABLE, "breaker"),
    (resilience.ProviderBusy("groq", "busy"), grpc.StatusCode.RESOURCE_EXHAUSTED, "busy"),
    (RuntimeError("odd"), grpc.StatusCode.INTERNAL, "error"),
])
async def test_each_failure_has_its_own_status_and_no_words_from_the_model(stub, models, error, code, details):
    client, token = stub
    models.main.reply = error

    assert await failure_of(client, token, ask()) == (code, details)


@pytest.mark.asyncio
async def test_neither_the_prompt_nor_the_reply_is_ever_logged(stub, models, caplog):
    client, token = stub
    models.main.reply = answer(text="SECRET-REPLY")
    caplog.set_level(logging.DEBUG)

    await client.Complete(ask(text="SECRET-PROMPT"), metadata=meta(token))
    models.main.reply = Status(500)
    await failure_of(client, token, ask(text="SECRET-PROMPT"))

    assert "SECRET" not in caplog.text
