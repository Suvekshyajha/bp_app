"""The orchestrator's side of the records relay (relay.proto).

It opens one stream to the retriever (`Serve`) and answers each records call that comes down it:
  1. the ticket must be one the orchestrator issued and that is still open (else PERMISSION_DENIED);
  2. the user is the TICKET's, never one the retriever names (`records_client` overwrites user_id);
  3. the call goes to the records service and the answer goes back up the stream.

If the stream breaks it reconnects, waiting a random, growing time between tries. While it is down the
retriever treats records as unavailable and chat goes on with fixed text. Nothing a call holds, no
ticket and no user is ever logged.
"""

import asyncio
import logging
import os
import time

import grpc

import records_client
import relay_pb2
import relay_pb2_grpc
import tickets
from common import resilience

logger = logging.getLogger(__name__)

ENABLED = os.getenv("RECORDS_RELAY_ENABLED", "true").strip().lower() != "false"

# Same settings as the chat client: the relay goes to the same retriever port
ADDRESS = os.getenv("CHAT_SERVICE_ADDRESS") or os.getenv("RETRIEVER_ADDRESS") or "localhost:50051"
TOKEN = os.getenv("CHAT_SERVICE_TOKEN") or None
TLS_CA = os.getenv("CHAT_TLS_CA")
TLS_CLIENT_CERT = os.getenv("CHAT_TLS_CLIENT_CERT")
TLS_CLIENT_KEY = os.getenv("CHAT_TLS_CLIENT_KEY")

MAX_AT_ONCE = 64
STABLE_SECONDS = 10.0  # a stream that lasted this long counts as working: the back-off starts again

PERMISSION_DENIED = grpc.StatusCode.PERMISSION_DENIED.value[0]

_task: asyncio.Task | None = None


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _make_channel() -> grpc.aio.Channel:
    if bool(TLS_CLIENT_CERT) != bool(TLS_CLIENT_KEY):
        raise RuntimeError("Set both CHAT_TLS_CLIENT_CERT and CHAT_TLS_CLIENT_KEY, or neither.")

    if TLS_CA:
        client = TLS_CLIENT_CERT and TLS_CLIENT_KEY
        credentials = grpc.ssl_channel_credentials(
            root_certificates=_read(TLS_CA),
            private_key=_read(TLS_CLIENT_KEY) if client else None,
            certificate_chain=_read(TLS_CLIENT_CERT) if client else None,
        )
        return grpc.aio.secure_channel(ADDRESS, credentials)

    return grpc.aio.insecure_channel(ADDRESS)


# Only this service may end an account or read all of it at once: the chat service never needs to. ClaimDueReminders
# and AddDueRecurring name no user at all: they are about everyone's
NOT_RELAYED = {"EraseUser", "ExportRows", "ClaimDueReminders", "AddDueRecurring"}


def _metadata() -> tuple:
    named = (("x-relay-instance", tickets.INSTANCE),)

    return (("authorization", f"Bearer {TOKEN}"), *named) if TOKEN else named


async def answer(call: relay_pb2.RelayCall) -> relay_pb2.RelayReply:
    """The reply to one call. Never raises: every failure is a code the retriever can read."""

    user_id = tickets.lookup(call.ticket)

    if user_id is None:
        return relay_pb2.RelayReply(call_id=call.call_id, code=PERMISSION_DENIED, details="ticket")

    if call.method in NOT_RELAYED:
        return relay_pb2.RelayReply(call_id=call.call_id, code=PERMISSION_DENIED, details="method")

    try:
        code, reply, details = await records_client.call(call.method, call.request, user_id)
    except Exception as error:  # a bug here must not take the stream down
        logger.error("Records relay call failed (%s)", type(error).__name__)
        code, reply, details = grpc.StatusCode.INTERNAL.value[0], b"", "relay"

    return relay_pb2.RelayReply(call_id=call.call_id, reply=reply, code=code, details=details)


async def _session(channel: grpc.aio.Channel) -> None:
    """One stream, from the hello until it ends."""

    stream = relay_pb2_grpc.RecordsRelayStub(channel).Serve(metadata=_metadata())
    write_lock = asyncio.Lock()
    limit = asyncio.Semaphore(MAX_AT_ONCE)
    running: set[asyncio.Task] = set()

    async def handle(call):
        try:
            reply = await answer(call)

            async with write_lock:
                await stream.write(reply)
        except Exception:  # the stream is gone: the read loop ends too
            pass
        finally:
            limit.release()

    try:
        await stream.write(relay_pb2.RelayReply())  # the hello

        while (call := await stream.read()) is not grpc.aio.EOF:
            await limit.acquire()
            task = asyncio.get_running_loop().create_task(handle(call))
            running.add(task)
            task.add_done_callback(running.discard)
    finally:
        stream.cancel()

        for task in list(running):
            task.cancel()


async def run() -> None:
    """Keep the stream open until cancelled."""

    attempt = 0

    while True:
        started = time.monotonic()
        channel = None

        try:
            channel = _make_channel()
            await _session(channel)
        except asyncio.CancelledError:
            raise
        except grpc.aio.AioRpcError as error:
            logger.warning("Records relay stream ended (%s)", error.code().name)
        except Exception as error:
            logger.warning("Records relay stream failed (%s)", type(error).__name__)
        finally:
            if channel is not None:
                await channel.close()

        attempt = 0 if time.monotonic() - started >= STABLE_SECONDS else attempt + 1
        await asyncio.sleep(resilience.backoff(attempt, base=0.5, cap=8.0))


def start() -> None:
    """Start the worker in the running loop (once). RECORDS_RELAY_ENABLED=false leaves it off."""

    global _task

    if ENABLED and (_task is None or _task.done()):
        _task = asyncio.get_running_loop().create_task(run())


async def stop() -> None:
    global _task

    if _task is not None:
        _task.cancel()

        try:
            await _task
        except asyncio.CancelledError:
            pass

    _task = None
    await records_client.close()
