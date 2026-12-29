"""A stand-in for the chat service: the real relay (relay_hub, records_client) without a model, Qdrant or chats.

ListFacts answers with the names of the user's Tracker lists, read from the records service through the orchestrator
that sent the request. Started by stack.py in backend/retriever with the port as its argument.
"""

import asyncio
import os
import sys

sys.path.insert(0, os.getcwd())

import grpc

import chat_pb2
import chat_pb2_grpc
import records_client
import records_pb2
import relay_hub
import relay_pb2_grpc
from common.grpc_server import server_interceptors


class Lists(chat_pb2_grpc.HistoryServiceServicer):
    async def ListFacts(self, request, context):
        try:
            found = await asyncio.to_thread(records_client.call, "ListTrackerLists", records_pb2.UserRequest(user_id=request.user_id))
        except records_client.RecordsUnavailable:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "records")

        return chat_pb2.ListFactsResponse(facts=[chat_pb2.Fact(id=one.id, content=one.name) for one in found.lists])


async def main() -> None:
    server = grpc.aio.server(interceptors=[*server_interceptors(os.environ["CHAT_SERVICE_TOKEN"]), relay_hub.TicketInterceptor()])
    chat_pb2_grpc.add_HistoryServiceServicer_to_server(Lists(), server)
    relay_pb2_grpc.add_RecordsRelayServicer_to_server(relay_hub.hub, server)
    server.add_insecure_port(f"127.0.0.1:{sys.argv[1]}")
    await server.start()
    await server.wait_for_termination()


asyncio.run(main())
