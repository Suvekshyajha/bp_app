"""A stand-in orchestrator for the retriever's tests.

The real hub (`relay_hub.hub`) is served on a free port, and a forwarder plays the orchestrator's part:
it opens the stream and sends each records call to the real records service (a child process, see
conftest) with the service token. It does not check tickets or set users: that is the orchestrator's
job and is tested in the orchestrator. `point_at` aims it somewhere else (an address nobody listens on
makes records "away").
"""

import asyncio
import threading

import grpc

import records_pb2
import relay_hub
import relay_pb2
import relay_pb2_grpc

_PATH = "/" + records_pb2.DESCRIPTOR.services_by_name["RecordsService"].full_name + "/"


class RelayRig:
    def __init__(self, records_address: str, token: str):
        self.address, self.token = records_address, token
        self.real = records_address
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._stop = None
        self._channels: dict = {}
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        assert self._ready.wait(15), "the relay did not start for the tests"

        return self

    def point_at(self, address: str | None = None) -> None:
        self.address = address or self.real

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._main())

    async def _forward(self, call: relay_pb2.RelayCall) -> relay_pb2.RelayReply:
        address = self.address
        channel = self._channels.get(address)

        if channel is None:
            channel = self._channels[address] = grpc.aio.insecure_channel(address)

        try:
            reply = await channel.unary_unary(_PATH + call.method)(
                call.request, timeout=10, metadata=(("authorization", f"Bearer {self.token}"),),
            )
            return relay_pb2.RelayReply(call_id=call.call_id, reply=reply)
        except grpc.aio.AioRpcError as error:
            code = error.code()
            details = {grpc.StatusCode.UNAVAILABLE: "unreachable", grpc.StatusCode.DEADLINE_EXCEEDED: "timeout"}.get(
                code, error.details() or "")

            return relay_pb2.RelayReply(call_id=call.call_id, code=code.value[0], details=details)

    async def _main(self):
        self._stop = asyncio.Event()
        server = grpc.aio.server()
        relay_pb2_grpc.add_RecordsRelayServicer_to_server(relay_hub.hub, server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stream = relay_pb2_grpc.RecordsRelayStub(channel).Serve()
            await stream.write(relay_pb2.RelayReply())
            running = set()

            async def handle(call):
                await stream.write(await self._forward(call))

            async def read():
                while (call := await stream.read()) is not grpc.aio.EOF:
                    task = asyncio.get_running_loop().create_task(handle(call))
                    running.add(task)
                    task.add_done_callback(running.discard)

            reader = asyncio.get_running_loop().create_task(read())

            while not relay_hub.hub.connected():
                await asyncio.sleep(0.01)

            self._ready.set()
            await self._stop.wait()
            reader.cancel()
            stream.cancel()

        for channel in self._channels.values():
            await channel.close()

        await server.stop(None)

    def stop(self):
        if self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)
            self._thread.join(timeout=10)
