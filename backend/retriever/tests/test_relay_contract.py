"""The relay contract: both sides can build, read and carry its messages."""

import asyncio

import grpc

import relay_pb2
import relay_pb2_grpc


def test_messages_round_trip_with_binary_bytes():
    call = relay_pb2.RelayCall(call_id=7, ticket="t", method="SaveRecord", request=b"\x00\xff\x10")
    reply = relay_pb2.RelayReply(call_id=7, reply=b"\x01\x02", code=5, details="not found")

    assert relay_pb2.RelayCall.FromString(call.SerializeToString()) == call
    assert relay_pb2.RelayReply.FromString(reply.SerializeToString()) == reply


def test_the_hello_is_an_empty_reply_with_call_id_zero():
    hello = relay_pb2.RelayReply()

    assert hello.call_id == 0 and hello.code == 0 and hello.reply == b""


def test_the_service_is_a_two_way_stream_served_by_the_retriever_side():
    async def check():
        class Hub(relay_pb2_grpc.RecordsRelayServicer):
            async def Serve(self, request_iterator, context):
                hello = await anext(request_iterator)
                assert hello.call_id == 0
                yield relay_pb2.RelayCall(call_id=1, ticket="x", method="Health", request=b"")
                answer = await anext(request_iterator)
                assert answer.call_id == 1 and answer.code == 0

        server = grpc.aio.server()
        relay_pb2_grpc.add_RecordsRelayServicer_to_server(Hub(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stream = relay_pb2_grpc.RecordsRelayStub(channel).Serve()
            await stream.write(relay_pb2.RelayReply())
            call = await stream.read()
            assert call.method == "Health"
            await stream.write(relay_pb2.RelayReply(call_id=call.call_id, reply=b"ok"))
            await stream.done_writing()

        await server.stop(None)

    asyncio.run(check())
