"""LlmService. The model calls themselves arrive in the next tasks (Complete, Stream)."""

import grpc

import llm_pb2_grpc


class LlmServicer(llm_pb2_grpc.LlmServiceServicer):
    async def Complete(self, request, context):
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Not available yet.")

    async def Stream(self, request, context):
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Not available yet.")
        yield  # pragma: no cover  (makes this a generator)
