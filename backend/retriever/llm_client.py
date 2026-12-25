"""The retriever's only way to a language model: the LLM service, through llm.proto.

`main`, `care`, `reader` and `study` look like the Groq clients they replace: `await client.chat.completions.create(
model=..., messages=..., temperature=..., reasoning_effort=..., timeout=..., stream=...)`, with the same
reply shape (`choices[0].message.content`, `usage`, `model`; for a stream `choices[0].delta.content` and
`x_groq.usage`). Nothing else in this service holds a model key.

A call carries the service token and the request id. It is counted under the provider "llm" (counts and
times only: the service already limits and guards the model, a second limit here would only shrink it).
Failures come back as the errors the code already handles: `.status_code` 429 / 413 / 5xx, a timeout, a
connection error, `resilience.CircuitOpen` and `resilience.ProviderBusy`. Never logs a prompt or a reply.
"""

import logging
import os
import re
import time
import weakref
from types import SimpleNamespace

import grpc
from dotenv import load_dotenv

import llm_pb2
import llm_pb2_grpc
from common import resilience
from common.log import get_request_id

load_dotenv()

logger = logging.getLogger(__name__)

ADDRESS = os.getenv("LLM_SERVICE_ADDRESS", "localhost:50053")
TOKEN = os.getenv("LLM_SERVICE_TOKEN") or None
TLS_CA = os.getenv("LLM_TLS_CA")
TLS_CLIENT_CERT = os.getenv("LLM_TLS_CLIENT_CERT")
TLS_CLIENT_KEY = os.getenv("LLM_TLS_CLIENT_KEY")
# A whole reply, when the caller names no time: the model's own limit (30 s) plus the trip
DEFAULT_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
TRIP_SECONDS = 10.0
# An answer being written can take a while; this only stops one that never ends
STREAM_DEADLINE_SECONDS = float(os.getenv("LLM_STREAM_DEADLINE_SECONDS", "300"))

_KEYS = {"main": llm_pb2.KEY_MAIN, "care": llm_pb2.KEY_CARE, "reader": llm_pb2.KEY_READER, "study": llm_pb2.KEY_STUDY}
_HTTP = re.compile(r"http=(\d+)")
_RETRY = re.compile(r"retry-after=([\d.]+)")


class LLMError(Exception):
    """The language-model service failed in a way with no better name."""


class LLMStatusError(LLMError):
    """The model answered with an HTTP status (carried in `status_code`, like the Groq client's errors)."""

    def __init__(self, status_code: int, retry_after: float = 0.0):
        super().__init__(f"model answered {status_code}")
        self.status_code = status_code
        self.response = SimpleNamespace(headers={"retry-after": f"{retry_after:g}"} if retry_after else {})


class LLMTimeoutError(LLMError, TimeoutError):
    """The model was too slow."""


class LLMConnectionError(LLMError, ConnectionError):
    """The model, or the LLM service, could not be reached."""


# ---------- The channel (one per event loop: an aio channel belongs to the loop that made it) ----------

_channels: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _make_channel(address: str) -> grpc.aio.Channel:
    # Half a client certificate would silently turn mutual TLS off: refuse
    if bool(TLS_CLIENT_CERT) != bool(TLS_CLIENT_KEY):
        raise RuntimeError("Set both LLM_TLS_CLIENT_CERT and LLM_TLS_CLIENT_KEY, or neither.")

    if TLS_CA:
        client = TLS_CLIENT_CERT and TLS_CLIENT_KEY
        credentials = grpc.ssl_channel_credentials(
            root_certificates=_read(TLS_CA),
            private_key=_read(TLS_CLIENT_KEY) if client else None,
            certificate_chain=_read(TLS_CLIENT_CERT) if client else None,
        )
        return grpc.aio.secure_channel(address, credentials)

    return grpc.aio.insecure_channel(address)


def configure(address: str | None = None, token: str | None = None) -> None:
    """Point the client somewhere else (tests) and drop the open channels."""

    global ADDRESS, TOKEN
    ADDRESS = address or ADDRESS
    TOKEN = token if token is not None else TOKEN
    _channels.clear()


def _stub():
    import asyncio

    loop = asyncio.get_running_loop()
    found = _channels.get(loop)

    if found is None:
        channel = _make_channel(ADDRESS)
        found = _channels[loop] = (channel, llm_pb2_grpc.LlmServiceStub(channel))

    return found[1]


def _metadata() -> tuple:
    found = []

    if TOKEN:
        found.append(("authorization", f"Bearer {TOKEN}"))

    request_id = get_request_id()

    if request_id:
        found.append(("x-request-id", request_id))

    return tuple(found)


# ---------- Counting ----------

def _count(op: str, started: float, error: BaseException | None = None) -> None:
    counted = resilience.provider("llm")
    counted.limit = counted.threshold = 0  # counts and times only
    counted.record(op, "ok" if error is None else resilience.kind_of(error), time.monotonic() - started)


# ---------- Errors back into the errors the code knows ----------

def translate(error: grpc.aio.AioRpcError) -> Exception:
    code, details = error.code(), error.details() or ""
    found = _HTTP.search(details)
    status = int(found.group(1)) if found else 0
    wait = float(_RETRY.search(details).group(1)) if _RETRY.search(details) else 0.0

    if code == grpc.StatusCode.RESOURCE_EXHAUSTED:
        if details == "busy":
            return resilience.ProviderBusy("llm", "busy")

        return LLMStatusError(status or 429, wait)

    if code == grpc.StatusCode.UNAVAILABLE:
        if details == "breaker":
            return resilience.CircuitOpen("llm", "not answering")

        return LLMStatusError(status, wait) if status else LLMConnectionError("language model unreachable")

    if code == grpc.StatusCode.DEADLINE_EXCEEDED:
        return LLMTimeoutError("language model too slow")

    if code == grpc.StatusCode.INVALID_ARGUMENT:
        return LLMStatusError(status or 400)

    if code == grpc.StatusCode.UNAUTHENTICATED:
        logger.error("LLM service refused the call: check LLM_SERVICE_TOKEN")
        return LLMError("LLM service refused the token")

    return LLMError(f"LLM service failed ({code.name})")


# ---------- The replies, shaped like the Groq client's ----------

def _usage(message):
    if not message.HasField("usage"):
        return None

    return SimpleNamespace(prompt_tokens=message.usage.prompt_tokens, completion_tokens=message.usage.completion_tokens)


def _reply(message) -> SimpleNamespace:
    return SimpleNamespace(
        model=message.model, usage=_usage(message),
        choices=[SimpleNamespace(message=SimpleNamespace(content=message.text))],
    )


def _piece(chunk) -> SimpleNamespace:
    return SimpleNamespace(
        model=chunk.model, choices=[SimpleNamespace(delta=SimpleNamespace(content=chunk.text))],
        x_groq=SimpleNamespace(usage=_usage(chunk)),
    )


class _Stream:
    """The pieces of an answer. Dropping it, or `close()`, stops the call so the service frees its slot."""

    def __init__(self, call, first, started: float):
        self._call, self._first, self._started, self._done = call, first, started, False
        weakref.finalize(self, self._stop, call).atexit = False

    @staticmethod
    def _stop(call) -> None:
        call.cancel()

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._first is not None:
            found, self._first = self._first, None
            return _piece(found)

        if self._done:
            raise StopAsyncIteration

        try:
            chunk = await self._call.read()
        except grpc.aio.AioRpcError as error:
            self._done = True
            failure = translate(error)
            _count("stream", self._started, failure)
            raise failure from None
        except BaseException as error:
            self._done = True
            _count("stream", self._started, error)
            raise

        if chunk is grpc.aio.EOF:
            self._done = True
            _count("stream", self._started)
            raise StopAsyncIteration

        return _piece(chunk)

    async def close(self) -> None:
        if not self._done:
            self._done = True
            _count("stream", self._started, GeneratorExit())

        self._call.cancel()


class _Completions:
    def __init__(self, key: str):
        self._key = key

    async def create(
        self, *, model: str, messages: list[dict], temperature: float | None = None,
        reasoning_effort: str | None = None, timeout: float | None = None, stream: bool = False, step: str = "",
    ):
        request = llm_pb2.CompleteRequest(
            key=_KEYS[self._key], model=model, step=step or "",
            messages=[llm_pb2.Message(role=m["role"], content=m["content"]) for m in messages],
            reasoning_effort=reasoning_effort or "", timeout_seconds=timeout or 0,
        )

        if temperature is not None:
            request.temperature = temperature

        started = time.monotonic()

        if stream:
            call = _stub().Stream(request, timeout=STREAM_DEADLINE_SECONDS, metadata=_metadata())

            try:
                # The first piece is waited for here: a limit or "too large" must come out of create()
                first = await call.read()
            except grpc.aio.AioRpcError as error:
                failure = translate(error)
                _count("stream", started, failure)
                raise failure from None
            except BaseException as error:
                call.cancel()
                _count("stream", started, error)
                raise

            if first is grpc.aio.EOF:
                _count("stream", started)
                ended = _Stream(call, None, started)
                ended._done = True

                return ended

            return _Stream(call, first, started)

        try:
            reply = await _stub().Complete(
                request, timeout=(timeout or DEFAULT_TIMEOUT_SECONDS) + TRIP_SECONDS, metadata=_metadata(),
            )
        except grpc.aio.AioRpcError as error:
            failure = translate(error)
            _count("complete", started, failure)
            raise failure from None
        except BaseException as error:
            _count("complete", started, error)
            raise

        _count("complete", started)

        return _reply(reply)


class Client:
    """Looks like a Groq client where the app uses it: `client.chat.completions.create`."""

    def __init__(self, key: str):
        self.chat = SimpleNamespace(completions=_Completions(key))


main = Client("main")
care = Client("care")
reader = Client("reader")
study = Client("study")
