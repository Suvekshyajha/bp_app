"""gRPC must survive a test that ends with a call still open (see the event loop note in conftest.py)."""

import asyncio

import grpc


async def _echo(messages, context):
    async for message in messages:
        yield message


class _Echo(grpc.GenericRpcHandler):
    def service(self, details):
        return grpc.stream_stream_rpc_method_handler(_echo, bytes, bytes)


async def _one_message():
    server = grpc.aio.server()
    server.add_generic_rpc_handlers((_Echo(),))
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    call = grpc.aio.insecure_channel(f"127.0.0.1:{port}").stream_stream("/a/b", bytes, bytes)()
    await call.write(b"x")

    return await call.read()  # returns with the call, channel and server open; the loop closes right after


def test_a_call_left_open_when_its_loop_closes_does_not_stop_later_calls():
    async def in_time():
        return await asyncio.wait_for(_one_message(), 5)

    for _ in range(5):
        assert asyncio.run(in_time()) == b"x"
