"""The retriever's side of the records relay (relay.proto).

The retriever has no path to the records service. The orchestrator opens one long stream to it
(`Serve`); each records call goes down that stream with the ticket of the request it belongs to, and
the answer comes back up the same stream. The orchestrator checks the ticket and decides the user.

Several orchestrators may be connected, one stream each. A ticket begins with the name of the orchestrator that made it
("<name>.<secret>"), and only that one knows it, so its calls go down that one's stream.

This module works in bytes: it sends a method name and a serialised request and returns the reply's
status code, details and bytes. `records_client` turns those into messages and exceptions.

Nothing here logs what a call or reply holds, a ticket or a user.
"""

import asyncio
import concurrent.futures
import contextvars
import inspect
import itertools
import threading

import grpc

import relay_pb2
import relay_pb2_grpc

HELLO_SECONDS = 10.0
DEFAULT_TIMEOUT_SECONDS = 15.0

# The ticket of the request being served, set for the whole handler (and for threads and tasks it starts)
current_ticket: contextvars.ContextVar[str | None] = contextvars.ContextVar("relay_ticket", default=None)

TICKET_HEADER = "x-relay-ticket"
INSTANCE_HEADER = "x-relay-instance"


def _ticket() -> str | None:
    """The ticket of the request being served. A seam for tests that run with no orchestrator."""

    return current_ticket.get()


class RelayUnavailable(Exception):
    """No orchestrator is connected, the stream broke, or the loop is gone. Nothing was done."""


class RelayTimeout(Exception):
    """The orchestrator did not answer in time."""


class Reply:
    """What came back: a gRPC status code number (0 = OK), the reply bytes and a short reason."""

    __slots__ = ("code", "reply", "details")

    def __init__(self, code: int, reply: bytes, details: str):
        self.code, self.reply, self.details = code, reply, details


class _Connection:
    """One open stream: its outgoing queue and the calls waiting on it."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.queue: asyncio.Queue = asyncio.Queue()
        self.lock = threading.Lock()
        self.pending: dict[int, concurrent.futures.Future] = {}
        self.closed = False

    def send(self, call: relay_pb2.RelayCall) -> concurrent.futures.Future:
        future: concurrent.futures.Future = concurrent.futures.Future()

        with self.lock:
            if self.closed:
                raise RelayUnavailable("closed")

            self.pending[call.call_id] = future

        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, call)
        except RuntimeError:  # the loop is closed
            self.forget(call.call_id)
            raise RelayUnavailable("loop") from None

        return future

    def forget(self, call_id: int) -> None:
        with self.lock:
            self.pending.pop(call_id, None)

    def answer(self, reply: relay_pb2.RelayReply) -> None:
        with self.lock:
            future = self.pending.pop(reply.call_id, None)

        # An unknown or late id (the caller gave up) is ignored
        if future is not None and not future.done():
            future.set_result(Reply(reply.code, reply.reply, reply.details))

    def fail(self) -> None:
        """The stream ended: every call still waiting is unavailable."""

        with self.lock:
            self.closed = True
            waiting, self.pending = list(self.pending.values()), {}

        for future in waiting:
            if not future.done():
                future.set_exception(RelayUnavailable("stream ended"))


class RelayHub(relay_pb2_grpc.RecordsRelayServicer):
    def __init__(self):
        self._ids = itertools.count(1)
        self._connections: dict[str, _Connection] = {}  # by the orchestrator's name
        self._lock = threading.Lock()

    def connected(self) -> bool:
        with self._lock:
            return any(not conn.closed for conn in self._connections.values())

    async def Serve(self, request_iterator, context):
        conn = _Connection(asyncio.get_running_loop())

        try:
            hello = await asyncio.wait_for(anext(request_iterator), HELLO_SECONDS)
        except (asyncio.TimeoutError, StopAsyncIteration):
            return

        if hello.call_id != 0:
            return

        name = dict(context.invocation_metadata() or ()).get(INSTANCE_HEADER, "")

        # A new stream replaces the old one of the same orchestrator (it reconnected), never another's
        with self._lock:
            old, self._connections[name] = self._connections.get(name), conn

        if old is not None:
            old.fail()
            old.loop.call_soon_threadsafe(old.queue.put_nowait, None)

        async def read_replies():
            try:
                async for reply in request_iterator:
                    conn.answer(reply)
            except Exception:  # a broken stream ends like a closed one
                pass
            finally:
                conn.fail()
                conn.queue.put_nowait(None)

        reader = asyncio.get_running_loop().create_task(read_replies())

        try:
            while (call := await conn.queue.get()) is not None:
                yield call
        finally:
            conn.fail()
            reader.cancel()

            with self._lock:
                if self._connections.get(name) is conn:
                    del self._connections[name]

    def _send(self, method: str, request_bytes: bytes, ticket: str | None):
        if not ticket:
            raise RelayUnavailable("no ticket")

        with self._lock:
            conn = self._connections.get(ticket.rpartition(".")[0])

        if conn is None:
            raise RelayUnavailable("no relay")

        call = relay_pb2.RelayCall(call_id=next(self._ids), ticket=ticket, method=method, request=request_bytes)

        return conn, call, conn.send(call)

    def call_sync(self, method: str, request_bytes: bytes, ticket: str | None = None,
                  timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Reply:
        """For code that runs in a thread. Blocks until the answer, the stream breaking or the timeout."""

        conn, call, future = self._send(method, request_bytes, ticket if ticket is not None else _ticket())

        try:
            return future.result(timeout)
        except concurrent.futures.TimeoutError:
            conn.forget(call.call_id)
            raise RelayTimeout(method) from None

    async def call_async(self, method: str, request_bytes: bytes, ticket: str | None = None,
                         timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Reply:
        conn, call, future = self._send(method, request_bytes, ticket if ticket is not None else _ticket())

        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), timeout)
        except asyncio.TimeoutError:
            conn.forget(call.call_id)
            raise RelayTimeout(method) from None


hub = RelayHub()


class TicketInterceptor(grpc.aio.ServerInterceptor):
    """Puts the request's relay ticket (sent by the orchestrator) where `relay_hub.call_*` can find it.

    The ticket is read from metadata only; whatever the retriever's own code does cannot name another.
    It lives in a contextvar, which threads started with asyncio.to_thread and tasks copy.
    """

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)

        if handler is None or handler.request_streaming:
            return handler

        ticket = dict(handler_call_details.invocation_metadata or ()).get(TICKET_HEADER)

        if handler.unary_unary:
            original = handler.unary_unary

            async def unary(request, context):
                token = current_ticket.set(ticket)
                try:
                    return await original(request, context)
                finally:
                    current_ticket.reset(token)

            return grpc.unary_unary_rpc_method_handler(
                unary, request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        if handler.unary_stream:
            original = handler.unary_stream

            if inspect.isasyncgenfunction(original):
                async def stream(request, context):
                    token = current_ticket.set(ticket)
                    try:
                        async for item in original(request, context):
                            yield item
                    finally:
                        current_ticket.reset(token)
            else:
                async def stream(request, context):
                    token = current_ticket.set(ticket)
                    try:
                        return await original(request, context)
                    finally:
                        current_ticket.reset(token)

            return grpc.unary_stream_rpc_method_handler(
                stream, request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        return handler
