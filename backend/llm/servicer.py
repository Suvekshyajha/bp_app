"""LlmService: a prompt in, the model's words out. No user, no storage, no text in any log line."""

import logging

import grpc

import clients
import errors
import llm_pb2
import llm_pb2_grpc
from common import usage

logger = logging.getLogger(__name__)

KEY_NAMES = {
    llm_pb2.KEY_MAIN: "main", llm_pb2.KEY_CARE: "care", llm_pb2.KEY_READER: "reader", llm_pb2.KEY_STUDY: "study",
}


def _arguments(request) -> dict:
    """What `chat.completions.create` is given. Fields the caller left out are left out."""

    found = {
        "model": request.model,
        "messages": [{"role": message.role, "content": message.content} for message in request.messages],
    }

    if request.HasField("temperature"):
        found["temperature"] = request.temperature

    if request.reasoning_effort:
        found["reasoning_effort"] = request.reasoning_effort

    if request.timeout_seconds > 0:
        found["timeout"] = request.timeout_seconds

    return found


def _usage(spent):
    prompt = getattr(spent, "prompt_tokens", None)
    completion = getattr(spent, "completion_tokens", None)

    if not isinstance(prompt, int) or not isinstance(completion, int):
        return None

    return llm_pb2.Usage(prompt_tokens=prompt, completion_tokens=completion)


async def _checked(request, context) -> None:
    if not request.model or not request.messages:
        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "model and messages are required")

    if request.key not in KEY_NAMES:
        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "unknown key")


class LlmServicer(llm_pb2_grpc.LlmServiceServicer):
    async def Complete(self, request, context):
        await _checked(request, context)
        key = KEY_NAMES[request.key]

        try:
            response = await clients.for_key(key).chat.completions.create(**_arguments(request))
        except Exception as error:
            code, details = errors.describe(error)
            logger.warning("model call failed: key=%s step=%s %s %s", key, request.step or "-", code.name, details)
            await context.abort(code, details)

        model = getattr(response, "model", None) or request.model
        spent = getattr(response, "usage", None)
        usage.record(request.step or key, model, spent)
        reply = llm_pb2.CompleteReply(text=response.choices[0].message.content or "", model=model)
        counted = _usage(spent)

        if counted is not None:
            reply.usage.CopyFrom(counted)

        return reply

    async def Stream(self, request, context):
        await _checked(request, context)
        key = KEY_NAMES[request.key]
        label = request.step or key

        try:
            stream = await clients.for_key(key).chat.completions.create(**_arguments(request), stream=True)
        except Exception as error:
            code, details = errors.describe(error)
            logger.warning("model stream failed to start: key=%s step=%s %s %s", key, label, code.name, details)
            await context.abort(code, details)

        try:
            async for piece in stream:
                model = getattr(piece, "model", None) or request.model
                spent = getattr(getattr(piece, "x_groq", None), "usage", None)
                text = piece.choices[0].delta.content if piece.choices else ""
                counted = _usage(spent)

                if counted is not None:
                    usage.record(label, model, spent)

                if not text and counted is None:
                    continue

                chunk = llm_pb2.Chunk(text=text or "", model=model)

                if counted is not None:
                    chunk.usage.CopyFrom(counted)

                yield chunk
        except grpc.aio.AbortError:
            raise
        except Exception as error:
            code, details = errors.describe(error)
            logger.warning("model stream failed: key=%s step=%s %s %s", key, label, code.name, details)
            await context.abort(code, details)
        finally:
            # Ended, failed, or the caller went away: the call's slot must come back
            close = getattr(stream, "close", None)

            if close is not None:
                try:
                    await close()
                except Exception:
                    pass
