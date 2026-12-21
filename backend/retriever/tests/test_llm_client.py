"""The retriever's client of the LLM service: the Groq-shaped replies, the errors it gives back, and that
a stream that is dropped or closed stops the call. A fake LLM service stands in on a local port."""

import asyncio
import contextlib
import gc
import logging

import grpc
import pytest

import llm_client
import llm_pb2
import llm_pb2_grpc
from common import resilience

TOKEN = "llm-client-test-token"


class Fake(llm_pb2_grpc.LlmServiceServicer):
    """Answers from `complete` / `stream` (set by each test) and remembers what it was asked."""

    def __init__(self):
        self.requests, self.metadata, self.cancelled = [], [], asyncio.Event()
        self.complete = lambda request: llm_pb2.CompleteReply(text="hi", model="m-used")
        self.stream = lambda request: [llm_pb2.Chunk(text="a")]

    async def Complete(self, request, context):
        self.requests.append(request)
        self.metadata.append(dict(context.invocation_metadata()))
        result = self.complete(request)

        if isinstance(result, tuple):
            await context.abort(*result)

        return result

    async def Stream(self, request, context):
        self.requests.append(request)
        self.metadata.append(dict(context.invocation_metadata()))

        try:
            for item in self.stream(request):
                if isinstance(item, tuple):
                    await context.abort(*item)

                if item == "hang":
                    await asyncio.Event().wait()

                yield item
        except asyncio.CancelledError:
            self.cancelled.set()
            raise


@contextlib.asynccontextmanager
async def serving(fake):
    server = grpc.aio.server()
    llm_pb2_grpc.add_LlmServiceServicer_to_server(fake, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    llm_client.configure(f"127.0.0.1:{port}", TOKEN)

    try:
        yield
    finally:
        await server.stop(None)


def run(test):
    asyncio.run(test())


MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]


def test_a_reply_has_the_shape_the_groq_client_gave():
    async def test():
        fake = Fake()
        fake.complete = lambda r: llm_pb2.CompleteReply(text="Hello", model="m-used", usage=llm_pb2.Usage(prompt_tokens=3, completion_tokens=4))

        async with serving(fake):
            reply = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)

        assert reply.choices[0].message.content == "Hello" and reply.model == "m-used"
        assert (reply.usage.prompt_tokens, reply.usage.completion_tokens) == (3, 4)

    run(test)


def test_a_reply_without_tokens_has_usage_none():
    async def test():
        async with serving(Fake()):
            reply = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)

        assert reply.usage is None

    run(test)


def test_every_given_argument_reaches_the_service_and_the_token_goes_with_it():
    async def test():
        fake = Fake()

        async with serving(fake):
            await llm_client.care.chat.completions.create(
                model="m", messages=MESSAGES, temperature=0, reasoning_effort="low", timeout=7.5, step="care",
            )

        sent = fake.requests[0]

        assert sent.key == llm_pb2.KEY_CARE and sent.model == "m" and sent.step == "care"
        assert [(m.role, m.content) for m in sent.messages] == [("system", "s"), ("user", "u")]
        assert sent.HasField("temperature") and sent.temperature == 0
        assert (sent.reasoning_effort, sent.timeout_seconds) == ("low", 7.5)
        assert fake.metadata[0]["authorization"] == f"Bearer {TOKEN}"

    run(test)


def test_what_is_not_given_is_not_sent():
    async def test():
        fake = Fake()

        async with serving(fake):
            await llm_client.reader.chat.completions.create(model="m", messages=MESSAGES)

        sent = fake.requests[0]

        assert sent.key == llm_pb2.KEY_READER and not sent.HasField("temperature")
        assert (sent.reasoning_effort, sent.timeout_seconds) == ("", 0)

    run(test)


def test_an_argument_the_client_does_not_know_is_an_error_not_silently_dropped():
    async def test():
        async with serving(Fake()):
            with pytest.raises(TypeError):
                await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, top_p=0.1)

    run(test)


# ---------- Errors ----------

CASES = [
    ((grpc.StatusCode.RESOURCE_EXHAUSTED, "http=429"), "status", 429),
    ((grpc.StatusCode.RESOURCE_EXHAUSTED, "http=413"), "status", 413),
    ((grpc.StatusCode.UNAVAILABLE, "http=500"), "status", 500),
    ((grpc.StatusCode.UNAVAILABLE, "http=503"), "status", 503),
    ((grpc.StatusCode.INVALID_ARGUMENT, "http=400"), "status", 400),
    ((grpc.StatusCode.INVALID_ARGUMENT, "http=401"), "status", 401),
    ((grpc.StatusCode.RESOURCE_EXHAUSTED, "busy"), "busy", None),
    ((grpc.StatusCode.UNAVAILABLE, "breaker"), "breaker", None),
    ((grpc.StatusCode.UNAVAILABLE, "connection"), "connection", None),
    ((grpc.StatusCode.DEADLINE_EXCEEDED, "timeout"), "timeout", None),
    ((grpc.StatusCode.UNAUTHENTICATED, "no token"), "other", None),
    ((grpc.StatusCode.INTERNAL, "error"), "other", None),
]


def expect(kind, number, error):
    if kind == "status":
        assert isinstance(error, llm_client.LLMStatusError) and error.status_code == number
    elif kind == "busy":
        assert isinstance(error, resilience.ProviderBusy)
    elif kind == "breaker":
        assert isinstance(error, resilience.CircuitOpen)
    elif kind == "connection":
        assert isinstance(error, (llm_client.LLMConnectionError, ConnectionError))
    elif kind == "timeout":
        assert isinstance(error, (llm_client.LLMTimeoutError, TimeoutError))
    else:
        assert type(error) is llm_client.LLMError


@pytest.mark.parametrize("aborted, kind, number", CASES)
def test_a_failed_complete_comes_back_as_the_error_the_code_handles(aborted, kind, number):
    async def test():
        fake = Fake()
        fake.complete = lambda r: aborted

        async with serving(fake):
            with pytest.raises(Exception) as error:
                await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)

        expect(kind, number, error.value)

    run(test)


@pytest.mark.parametrize("aborted, kind, number", CASES)
def test_a_failed_stream_start_comes_out_of_create_not_out_of_the_loop(aborted, kind, number):
    async def test():
        fake = Fake()
        fake.stream = lambda r: [aborted]

        async with serving(fake):
            with pytest.raises(Exception) as error:
                await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)

        expect(kind, number, error.value)

    run(test)


def test_a_limit_carries_the_wait_the_model_asked_for():
    async def test():
        fake = Fake()
        fake.complete = lambda r: (grpc.StatusCode.RESOURCE_EXHAUSTED, "http=429 retry-after=12")

        async with serving(fake):
            with pytest.raises(llm_client.LLMStatusError) as error:
                await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)

        assert resilience.retry_after(error.value) == 12 and resilience.kind_of(error.value) == "rate_limit"

    run(test)


def test_a_service_that_is_not_running_is_a_connection_error():
    async def test():
        llm_client.configure("127.0.0.1:1", TOKEN)

        with pytest.raises(ConnectionError):
            await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, timeout=2)

    run(test)


# ---------- Streams ----------

def test_the_pieces_have_the_shape_of_the_groq_stream_and_the_tokens_ride_on_the_last():
    async def test():
        fake = Fake()
        fake.stream = lambda r: [
            llm_pb2.Chunk(text="Hel", model="m-used"), llm_pb2.Chunk(text="lo", model="m-used"),
            llm_pb2.Chunk(model="m-used", usage=llm_pb2.Usage(prompt_tokens=5, completion_tokens=2)),
        ]

        async with serving(fake):
            stream = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)
            pieces = [piece async for piece in stream]

        assert [p.choices[0].delta.content for p in pieces] == ["Hel", "lo", ""]
        assert [p.x_groq.usage is not None for p in pieces] == [False, False, True]
        assert (pieces[-1].x_groq.usage.prompt_tokens, pieces[-1].x_groq.usage.completion_tokens) == (5, 2)
        assert pieces[0].model == "m-used"

    run(test)


def test_an_empty_stream_is_an_empty_loop():
    async def test():
        fake = Fake()
        fake.stream = lambda r: []

        async with serving(fake):
            stream = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)

            assert [p async for p in stream] == []

    run(test)


def test_a_failure_halfway_gives_the_pieces_then_the_error():
    async def test():
        fake = Fake()
        fake.stream = lambda r: [llm_pb2.Chunk(text="a"), llm_pb2.Chunk(text="b"), (grpc.StatusCode.UNAVAILABLE, "connection")]
        got = []

        async with serving(fake):
            stream = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)

            with pytest.raises(ConnectionError):
                async for piece in stream:
                    got.append(piece.choices[0].delta.content)

        assert got == ["a", "b"]

    run(test)


def test_closing_a_stream_stops_the_call_on_the_service():
    async def test():
        fake = Fake()
        fake.stream = lambda r: [llm_pb2.Chunk(text="a"), "hang"]

        async with serving(fake):
            stream = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)
            assert (await stream.__anext__()).choices[0].delta.content == "a"

            await stream.close()
            await asyncio.wait_for(fake.cancelled.wait(), 3)

    run(test)


def test_dropping_a_stream_without_closing_it_stops_the_call_too():
    async def test():
        fake = Fake()
        fake.stream = lambda r: [llm_pb2.Chunk(text="a"), "hang"]

        async with serving(fake):
            stream = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES, stream=True)
            await stream.__anext__()
            del stream
            gc.collect()
            await asyncio.wait_for(fake.cancelled.wait(), 3)

    run(test)


# ---------- Around the call ----------

def test_calls_are_counted_under_llm_without_a_limit_or_a_breaker():
    async def test():
        fake = Fake()
        resilience.reset()

        async with serving(fake):
            await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)
            fake.complete = lambda r: (grpc.StatusCode.RESOURCE_EXHAUSTED, "http=429")

            with pytest.raises(llm_client.LLMStatusError):
                await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)

        view = resilience.snapshot()["providers"]["llm"]

        assert view["ops"]["complete"]["outcomes"] == {"ok": 1, "rate_limit": 1}
        assert view["limit"] == 0 and view["breaker"]["state"] == "closed"

    run(test)


def test_the_client_works_again_in_a_new_event_loop():
    async def once():
        async with serving(Fake()):
            reply = await llm_client.main.chat.completions.create(model="m", messages=MESSAGES)

        assert reply.choices[0].message.content == "hi"

    asyncio.run(once())
    asyncio.run(once())


def test_no_prompt_and_no_reply_is_ever_logged(caplog):
    async def test():
        fake = Fake()
        fake.complete = lambda r: llm_pb2.CompleteReply(text="SECRET-REPLY")
        caplog.set_level(logging.DEBUG)

        async with serving(fake):
            await llm_client.main.chat.completions.create(model="m", messages=[{"role": "user", "content": "SECRET-PROMPT"}])

        assert "SECRET" not in caplog.text

    run(test)
