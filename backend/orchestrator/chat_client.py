"""The orchestrator's connection to the chat service.

One gRPC channel, two stubs:
  - ChatService.Chat: server streaming. One call per question. Cancelling
    the call is how the stop button reaches the service.
  - HistoryService: plain request/response calls for the sidebar and the
    message list.
"""

import logging
import os
from datetime import timezone
from typing import AsyncIterator

import grpc
from dotenv import load_dotenv

import chat_pb2
import chat_pb2_grpc
import tickets
from common.log import get_request_id

load_dotenv()

logger = logging.getLogger(__name__)

CHAT_SERVICE_ADDRESS = os.getenv(
    "CHAT_SERVICE_ADDRESS",
    os.getenv("RETRIEVER_ADDRESS", "localhost:50051"),
)

# Shared secret the chat service requires on every call (CHAT_SERVICE_TOKEN
# there too). The service trusts the user_id we send, so this is what stops
# other programs on the network from asking for someone else's chats.
CHAT_SERVICE_TOKEN = os.getenv("CHAT_SERVICE_TOKEN") or None

# TLS. Set CHAT_TLS_CA to the certificate (file path) that signed the chat
# service's certificate and the connection is encrypted. For mutual TLS also
# set CHAT_TLS_CLIENT_CERT and CHAT_TLS_CLIENT_KEY.
CHAT_TLS_CA = os.getenv("CHAT_TLS_CA")
CHAT_TLS_CLIENT_CERT = os.getenv("CHAT_TLS_CLIENT_CERT")
CHAT_TLS_CLIENT_KEY = os.getenv("CHAT_TLS_CLIENT_KEY")

# A whole answer may take a while; history calls should be quick
CHAT_TIMEOUT_SECONDS = 120
# A distant database needs seconds for even a few queries
HISTORY_TIMEOUT_SECONDS = int(os.getenv("HISTORY_TIMEOUT_SECONDS", "25"))
# A summary asks the model, so it may take longer than a lookup
SPENDING_TYPES_TIMEOUT_SECONDS = 30  # above the 20 s the chat service gives the model
SUMMARY_TIMEOUT_SECONDS = int(os.getenv("JOURNAL_SUMMARY_TIMEOUT_SECONDS", "60"))
# Continuing a chat makes a summary with the model, which takes longer
CONTINUE_TIMEOUT_SECONDS = 90
# Study questions: up to five model calls at once, then a save
STUDY_TIMEOUT_SECONDS = int(os.getenv("STUDY_REQUEST_TIMEOUT_SECONDS", "150"))


ERASE_TIMEOUT_SECONDS = 120  # a user with years of chats; nobody waits for it


class ChatServiceError(Exception):
    """The chat service answered with an error (or could not be reached)."""

    def __init__(self, code: grpc.StatusCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


_channel: grpc.aio.Channel | None = None
_chat_stub: chat_pb2_grpc.ChatServiceStub | None = None
_history_stub: chat_pb2_grpc.HistoryServiceStub | None = None


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


TICKET_HEADER = "x-relay-ticket"


def _with_ticket(details, ticket: str):
    metadata = list(details.metadata or []) + [(TICKET_HEADER, ticket)]

    return grpc.aio.ClientCallDetails(
        details.method, details.timeout, metadata, details.credentials, details.wait_for_ready
    )


class _TicketForUnaryCalls(grpc.aio.UnaryUnaryClientInterceptor):
    """Every one-answer call made for a session user carries a relay ticket for that user, closed when
    the call ends (also on an error). The retriever hands the ticket back with each records call it makes
    for this request, and the orchestrator trusts the ticket's user, never one the retriever names."""

    async def intercept_unary_unary(self, continuation, client_call_details, request):
        user_id = getattr(request, "user_id", "")
        ticket = tickets.issue(user_id) if user_id else None

        try:
            if ticket:
                client_call_details = _with_ticket(client_call_details, ticket)

            return await (await continuation(client_call_details, request))
        finally:
            tickets.close(ticket)


_INTERCEPTORS = [_TicketForUnaryCalls()]


def _make_channel() -> grpc.aio.Channel:
    # Half a client certificate would silently turn mutual TLS off: refuse
    if bool(CHAT_TLS_CLIENT_CERT) != bool(CHAT_TLS_CLIENT_KEY):
        raise RuntimeError(
            "Set both CHAT_TLS_CLIENT_CERT and CHAT_TLS_CLIENT_KEY, or neither."
        )

    if CHAT_TLS_CA:
        client_cert = CHAT_TLS_CLIENT_CERT and CHAT_TLS_CLIENT_KEY

        credentials = grpc.ssl_channel_credentials(
            root_certificates=_read(CHAT_TLS_CA),
            private_key=_read(CHAT_TLS_CLIENT_KEY) if client_cert else None,
            certificate_chain=_read(CHAT_TLS_CLIENT_CERT) if client_cert else None,
        )

        return grpc.aio.secure_channel(CHAT_SERVICE_ADDRESS, credentials, interceptors=_INTERCEPTORS)

    logger.warning(
        "Talking to the chat service WITHOUT TLS (CHAT_TLS_CA is not set). "
        "Only do this on a private network."
    )

    if CHAT_SERVICE_TOKEN:
        logger.warning("The service token is being sent without encryption.")

    return grpc.aio.insecure_channel(CHAT_SERVICE_ADDRESS, interceptors=_INTERCEPTORS)


def _metadata() -> tuple:
    """Sent with every call."""

    if CHAT_SERVICE_TOKEN:
        return (("authorization", f"Bearer {CHAT_SERVICE_TOKEN}"), ("x-request-id", get_request_id()))

    return (("x-request-id", get_request_id()),)


def _stubs():
    """Create the channel on first use (it needs a running event loop)."""

    global _channel, _chat_stub, _history_stub

    if _channel is None:
        _channel = _make_channel()
        _chat_stub = chat_pb2_grpc.ChatServiceStub(_channel)
        _history_stub = chat_pb2_grpc.HistoryServiceStub(_channel)

    return _chat_stub, _history_stub


def _role_name(role: int) -> str:
    return {
        chat_pb2.ROLE_USER: "user",
        chat_pb2.ROLE_ASSISTANT: "assistant",
    }.get(role, "unknown")


def _iso(timestamp) -> str:
    return timestamp.ToDatetime(tzinfo=timezone.utc).isoformat()


def _budget_card(card) -> dict:
    """A list's budget as the browser reads it. Amounts stay text."""

    return {
        "list_id": card.list_id, "list_name": card.list_name, "checklist": card.checklist,
        "budget": card.budget, "unit": card.unit, "spent": card.spent, "planned": card.planned,
        "remaining": card.remaining, "over": card.over, "skipped": card.skipped,
        "missing": list(card.missing), "converted": list(card.converted),
        "items": [
            {"id": i.id, "name": i.name, "amount": i.amount, "unit": i.unit, "done": i.done}
            for i in card.items
        ],
        "as_of": _iso(card.as_of), "sentence": card.sentence,
    }


def _result_for_frontend(message) -> dict:
    """The shape the frontend's ContextPanel already reads."""

    payload = {
        "message_id": message.id,
        "role": _role_name(message.role),
        "content": message.content,
        "timestamp": _iso(message.created_at),
    }

    # Document excerpts also say where they came from. A past chat message has
    # an empty document_id and keeps exactly the shape it always had.
    if message.document_id:
        payload["document_id"] = message.document_id
        payload["filename"] = message.filename
        payload["chunk_index"] = message.chunk_index

        if message.section_title:
            payload["section_title"] = message.section_title

        if message.page:
            payload["page"] = message.page

        # Only the special kinds: plain text keeps the shape it always had
        if message.chunk_type and message.chunk_type != "text":
            payload["chunk_type"] = message.chunk_type

    # A web source: its address, and what was sent online to find it
    if message.source_kind == "web":
        payload.update(
            filename=message.filename,
            section_title=message.section_title,
            url=message.url,
            source_kind="web",
            web_query=message.web_query,
        )

    return {
        "id": message.id,
        "score": message.similarity,
        "payload": payload,
    }


# ---------- Chat ----------

async def chat(
    user_id: str,
    conversation_id: str,
    query: str,
    user_message_id: str | None = None,
    regenerate: bool = False,
    document_ids=(),
    web_mode: str = "",
    time_zone: str = "",
    space_id: str = "",
    temporary: bool = False,
) -> AsyncIterator[tuple[str, object]]:
    """Ask one question and yield what comes back, as (kind, value) pairs:

        ("context", [result, ...])     once, before the first token
        ("token", "text")              many
        ("done", {"answer": ..., ...}) once, when the answer is complete
        ("facts_proposed", {...})      optional, after done: facts to approve
        ("budget_card", {...})         optional, after done: a list's budget as it stands

    `user_message_id` is the idempotency key. Sending the same id and text
    again returns the saved answer instead of asking the model again.
    `regenerate=True` asks for a new answer to the same question.
    `document_ids` are the documents to search besides the chat (the chat
    service checks that they belong to this user).
    `space_id` is the space a new chat is made in; a chat that exists keeps its own.
    `temporary` = nothing is saved. Such a call carries no relay ticket, so the chat service could not reach the
    journal or the trackers for it even by mistake.

    Closing this generator (or cancelling the task reading it) cancels the
    gRPC call, and the service stops writing the answer.
    """

    chat_stub, _ = _stubs()

    ticket = None if temporary else tickets.issue(user_id)

    call = chat_stub.Chat(
        chat_pb2.ChatRequest(
            user_id=user_id,
            conversation_id=conversation_id,
            query=query,
            user_message_id=user_message_id or "",
            regenerate=regenerate,
            document_ids=list(document_ids),
            web_mode=web_mode,
            time_zone=time_zone,
            space_id=space_id,
            temporary=temporary,
        ),
        timeout=CHAT_TIMEOUT_SECONDS,
        metadata=_metadata() + (((TICKET_HEADER, ticket),) if ticket else ()),
    )
    try:
        async for event in call:
            kind = event.WhichOneof("event")

            if kind == "context":
                yield "context", [
                    _result_for_frontend(m) for m in event.context.messages
                ]

            elif kind == "token":
                yield "token", event.token.text

            elif kind == "done":
                yield "done", {
                    "answer": event.done.answer,
                    "user_message_id": event.done.user_message_id,
                    "assistant_message_id": event.done.assistant_message_id,
                }

            elif kind == "facts_proposed":
                yield "facts_proposed", _proposal(event.facts_proposed.proposal)

            elif kind == "budget_card":
                yield "budget_card", {
                    "assistant_message_id": event.budget_card.assistant_message_id,
                    "card": _budget_card(event.budget_card.card),
                }

    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error

    finally:
        call.cancel()  # harmless if the call already finished
        tickets.close(ticket)


# ---------- History ----------

async def list_conversations(
    user_id: str,
    limit: int,
    cursor: str | None,
    space_id: str = "",
) -> dict:
    """The user's chats, or those of one space."""

    _, history_stub = _stubs()

    try:
        response = await history_stub.ListConversations(
            chat_pb2.ListConversationsRequest(
                user_id=user_id,
                page_size=limit,
                page_token=cursor or "",
                space_id=space_id,
            ),
            timeout=HISTORY_TIMEOUT_SECONDS,
            metadata=_metadata(),
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error

    return {
        "items": [
            {
                "id": item.id,
                "title": item.title,
                "created_at": _iso(item.created_at),
                "updated_at": _iso(item.updated_at),
                "continued_from": item.continued_from or None,
                "continued_to": item.continued_to or None,
                "space_id": item.space_id,
            }
            for item in response.conversations
        ],
        "next_cursor": response.next_page_token or None,
    }


async def list_messages(
    user_id: str,
    conversation_id: str,
    limit: int,
    cursor: str | None,
) -> dict:
    _, history_stub = _stubs()

    try:
        response = await history_stub.ListMessages(
            chat_pb2.ListMessagesRequest(
                user_id=user_id,
                conversation_id=conversation_id,
                page_size=limit,
                page_token=cursor or "",
            ),
            timeout=HISTORY_TIMEOUT_SECONDS,
            metadata=_metadata(),
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error

    return {
        "items": [
            {
                "id": message.id,
                "role": _role_name(message.role),
                "content": message.content,
                "created_at": _iso(message.created_at),
                # The related past messages the answer was written with,
                # in the same shape the live "done" message uses
                "results": [_result_for_frontend(m) for m in message.context],
                "forgotten": message.forgotten,
                "attachments": [
                    {"document_id": a.document_id, "filename": a.filename}
                    for a in message.attachments
                ],
                "proposal": (
                    _proposal(message.proposal) if message.HasField("proposal") else None
                ),
                # The budgets this answer showed, as they were then
                "cards": [_budget_card(card) for card in message.cards],
            }
            for message in response.messages
        ],
        "next_cursor": response.next_page_token or None,
        "continued_from": response.continued_from or None,
        "continued_to": response.continued_to or None,
    }


async def continue_conversation(user_id: str, conversation_id: str) -> dict:
    """Start a new chat from a summary of this one (or get the one already
    started). Raises ChatServiceError: NOT_FOUND for a chat that is not the
    user's, UNAVAILABLE when the summary could not be made."""

    _, history_stub = _stubs()

    try:
        response = await history_stub.ContinueConversation(
            chat_pb2.ContinueRequest(user_id=user_id, conversation_id=conversation_id),
            timeout=CONTINUE_TIMEOUT_SECONDS,
            metadata=_metadata(),
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error

    return {"conversation_id": response.conversation_id, "title": response.title}


async def delete_conversation(user_id: str, conversation_id: str) -> None:
    """Delete a chat for good. Raises ChatServiceError (NOT_FOUND if the chat
    does not exist or is not this user's)."""

    _, history_stub = _stubs()

    try:
        await history_stub.DeleteConversation(
            chat_pb2.DeleteConversationRequest(
                user_id=user_id,
                conversation_id=conversation_id,
            ),
            timeout=HISTORY_TIMEOUT_SECONDS,
            metadata=_metadata(),
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error


async def list_memories(
    user_id: str,
    limit: int,
    cursor: str | None,
    search: str = "",
) -> dict:
    """The user's questions from all chats, or those related to `search`."""

    _, history_stub = _stubs()

    try:
        response = await history_stub.ListMemories(
            chat_pb2.ListMemoriesRequest(
                user_id=user_id,
                page_size=limit,
                page_token=cursor or "",
                search=search,
            ),
            timeout=HISTORY_TIMEOUT_SECONDS,
            metadata=_metadata(),
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error

    return {
        "items": [
            {
                "conversation_id": item.conversation_id,
                "conversation_title": item.conversation_title,
                "message_id": item.message_id,
                "question": item.question,
                "answer": item.answer,
                "created_at": _iso(item.created_at),
                "forgotten": item.forgotten,
            }
            for item in response.memories
        ],
        "next_cursor": response.next_page_token or None,
    }


async def set_message_forgotten(
    user_id: str,
    conversation_id: str,
    message_id: str,
    forgotten: bool,
) -> list[str]:
    """Forget a question and its answer, or remember them again. Raises
    ChatServiceError (NOT_FOUND if there is no such question for this user)."""

    _, history_stub = _stubs()

    try:
        response = await history_stub.SetMessageForgotten(
            chat_pb2.SetMessageForgottenRequest(
                user_id=user_id,
                conversation_id=conversation_id,
                message_id=message_id,
                forgotten=forgotten,
            ),
            timeout=HISTORY_TIMEOUT_SECONDS,
            metadata=_metadata(),
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error

    return list(response.message_ids)


# ---------- Facts ----------

def _fact(item) -> dict:
    return {
        "id": item.id,
        "content": item.content,
        "user_edited": item.user_edited,
        "created_at": _iso(item.created_at),
        "updated_at": _iso(item.updated_at),
        "conversation_id": item.conversation_id or None,
        "message_id": item.message_id or None,
    }


async def _history_call(method: str, request, timeout: float | None = None):
    _, history_stub = _stubs()

    try:
        return await getattr(history_stub, method)(
            request, timeout=timeout or HISTORY_TIMEOUT_SECONDS, metadata=_metadata()
        )
    except grpc.aio.AioRpcError as error:
        raise ChatServiceError(error.code(), error.details() or "") from error


def _proposed_item(f) -> dict:
    item = {"index": f.index, "kind": f.kind or "fact", "op": f.op, "text": f.text, "previous": f.previous}

    if item["kind"] == "journal":
        item.update(title=f.title, date=f.date, date_unsure=f.date_unsure)

    if item["kind"] == "reminder":
        item.update(date=f.date, time=f.time, repeat=f.repeat)

    if item["kind"] == "record":
        item.update(
            amount=f.amount, unit=f.unit, category=f.category, date=f.date, date_assumed=f.date_assumed,
            list_id=f.list_id, list_name=f.list_name,
            sets=f.sets, reps=f.reps, weight=f.weight, weight_unit=f.weight_unit, minutes=f.minutes,
            detail_text=f.detail_text,
        )

    return item


def _proposal(item) -> dict:
    """Facts proposed from one question, waiting for the user's approval."""

    return {
        "thread_id": item.thread_id,
        "conversation_id": item.conversation_id,
        "user_message_id": item.user_message_id,
        "assistant_message_id": item.assistant_message_id,
        "created_at": _iso(item.created_at),
        "items": [
            _proposed_item(f)
            for f in item.items
        ],
    }


async def list_facts(user_id: str) -> dict:
    """{"items": the facts, "proposals": the ones waiting for approval}"""

    response = await _history_call("ListFacts", chat_pb2.ListFactsRequest(user_id=user_id))
    return {
        "items": [_fact(item) for item in response.facts],
        "proposals": [_proposal(item) for item in response.proposals],
    }


async def resolve_fact_proposal(user_id: str, thread_id: str, decisions: list[dict]) -> dict:
    """Approve (optionally reworded) or reject each proposed fact or journal
    entry or number record. Returns {"remembered": saved facts, "journaled":
    entries saved, "recorded": number records saved}."""

    response = await _history_call(
        "ResolveFactProposal",
        chat_pb2.ResolveFactProposalRequest(
            user_id=user_id,
            thread_id=thread_id,
            decisions=[
                chat_pb2.FactDecision(
                    index=d["index"], approve=d["approve"], text=d.get("text") or "",
                    title=d.get("title") or "", date=d.get("date") or "",
                    amount=d.get("amount") or "", unit=d.get("unit") or "", category=d.get("category") or "",
                    list_id=d.get("list_id") or "",
                    **{key: d.get(key) or "" for key in ("sets", "reps", "weight", "weight_unit", "minutes", "time")},
                )
                for d in decisions
            ],
        ),
    )
    return {
        "remembered": list(response.remembered), "journaled": response.journaled, "recorded": response.recorded,
        "cards": [_budget_card(card) for card in response.cards],
        # Only when the card held a reminder
        **({"reminded": response.reminded, "reminder_problem": response.reminder_problem}
           if response.reminded or response.reminder_problem else {}),
    }


async def get_budget_status(user_id: str, list_id: str) -> dict:
    """Where a list's budget stands now. NOT_FOUND: not the user's, or no budget."""

    return _budget_card(await _history_call(
        "GetBudgetStatus", chat_pb2.BudgetStatusRequest(user_id=user_id, list_id=list_id),
    ))


async def tick_budget_item(
    user_id: str, conversation_id: str, record_id: str, done: bool, amount: str = "", unit: str = "",
) -> dict:
    """Tick or untick an item from its card. {"message_id": the confirmation added
    to the chat (empty when nothing changed), "text", "card": the budget now or None}."""

    response = await _history_call("TickBudgetItem", chat_pb2.TickBudgetRequest(
        user_id=user_id, conversation_id=conversation_id, record_id=record_id, done=done,
        amount=amount, unit=unit,
    ))

    return {
        "message_id": response.message_id, "text": response.text,
        "card": _budget_card(response.card) if response.HasField("card") else None,
    }


async def create_fact(user_id: str, content: str) -> dict:
    response = await _history_call(
        "CreateFact", chat_pb2.CreateFactRequest(user_id=user_id, content=content)
    )
    return _fact(response.fact)


async def update_fact(user_id: str, fact_id: str, content: str) -> dict:
    response = await _history_call(
        "UpdateFact",
        chat_pb2.UpdateFactRequest(user_id=user_id, fact_id=fact_id, content=content),
    )
    return _fact(response.fact)


async def delete_facts(user_id: str, fact_ids: list[str] | None) -> list[str]:
    """None = every fact of the user."""

    response = await _history_call(
        "DeleteFacts",
        chat_pb2.DeleteFactsRequest(
            user_id=user_id, fact_ids=list(fact_ids or []), all=fact_ids is None
        ),
    )
    return list(response.fact_ids)


async def erase_document(user_id: str, document_id: str) -> int:
    """Remove a document's excerpts and name from this user's chats."""

    response = await _history_call(
        "EraseDocument",
        chat_pb2.EraseDocumentRequest(user_id=user_id, document_id=document_id),
    )
    return response.messages


async def move_conversation(user_id: str, conversation_id: str, space_id: str) -> None:
    """Put a chat in a space, or in none (""). NOT_FOUND for a chat that is not the user's."""

    await _history_call("MoveConversation", chat_pb2.MoveConversationRequest(
        user_id=user_id, conversation_id=conversation_id, space_id=space_id,
    ))


async def erase_user(user_id: str) -> None:
    """Every chat, fact and search point of the user, for good. Safe to repeat."""

    await _history_call("EraseUser", chat_pb2.EraseUserRequest(user_id=user_id), timeout=ERASE_TIMEOUT_SECONDS)


async def forget_temporary(user_id: str, conversation_id: str) -> None:
    """A temporary chat was closed. Without this it leaves the memory an hour after its last message."""

    await _history_call("ForgetTemporary", chat_pb2.ForgetTemporaryRequest(user_id=user_id, conversation_id=conversation_id), timeout=5)


async def clear_space(user_id: str, space_id: str) -> None:
    """Take every chat out of a space that is about to be deleted."""

    await _history_call("ClearSpace", chat_pb2.ClearSpaceRequest(user_id=user_id, space_id=space_id))


async def generate_study_cards(user_id: str, document_ids: list[str], count: int, today: str) -> dict:
    """Make flashcards from the user's documents (the retriever asks the model and saves them)."""

    response = await _history_call(
        "GenerateStudyCards",
        chat_pb2.GenerateStudyCardsRequest(user_id=user_id, document_ids=document_ids, count=count, today=today),
        timeout=STUDY_TIMEOUT_SECONDS,
    )

    return {"saved": response.saved, "skipped": response.skipped, "document_names": list(response.document_names)}


async def study_quiz(user_id: str, document_ids: list[str], count: int, kind: str = "choice") -> dict:
    """A quiz from the user's documents. Nothing is saved."""

    response = await _history_call(
        "StudyQuiz", chat_pb2.StudyQuizRequest(user_id=user_id, document_ids=document_ids, count=count, kind=kind),
        timeout=STUDY_TIMEOUT_SECONDS,
    )

    return {"questions": [
        {
            "topic": item.topic, "question": item.question, "options": list(item.options), "correct": item.correct,
            "reason": item.reason, "passage": item.passage, "document_name": item.document_name, "page": item.page or None,
            "answer": item.answer, "points": list(item.points),
        }
        for item in response.questions
    ]}


async def study_mark(user_id: str, question: str, points: list[str], answer: str) -> dict:
    """Which key points of a short-answer question stand in the student's answer. Nothing is saved."""

    response = await _history_call(
        "StudyMark", chat_pb2.StudyMarkRequest(user_id=user_id, question=question, points=points, answer=answer),
        timeout=STUDY_TIMEOUT_SECONDS,
    )

    return {"there": list(response.there)}


async def study_guide(user_id: str, document_ids: list[str]) -> dict:
    """A study guide from the user's documents, with the passages its labels count. Nothing is saved."""

    response = await _history_call(
        "StudyGuide", chat_pb2.StudyGuideRequest(user_id=user_id, document_ids=document_ids),
        timeout=STUDY_TIMEOUT_SECONDS,
    )

    return {
        "guide": response.guide, "sources": [_result_for_frontend(item) for item in response.sources],
        "document_names": list(response.document_names), "partial": response.partial,
    }


async def study_ask(
    user_id: str, question: str, document_ids: list[str], extra: str, only_extra: bool, earlier: list[tuple[str, str]],
) -> dict:
    """Answer a question from the user's documents, with a separate web or AI part when `extra` asks for one."""

    response = await _history_call(
        "StudyAsk",
        chat_pb2.StudyAskRequest(
            user_id=user_id, question=question, document_ids=document_ids, extra=extra, only_extra=only_extra,
            earlier=[chat_pb2.StudyTurn(question=asked, answer=answer) for asked, answer in earlier],
        ),
        timeout=STUDY_TIMEOUT_SECONDS,
    )

    return {
        "covered": response.covered, "answer": response.answer,
        "sources": [_result_for_frontend(item) for item in response.sources],
        "extra": response.extra, "extra_kind": response.extra_kind,
        "extra_sources": [_result_for_frontend(item) for item in response.extra_sources],
    }


async def close() -> None:
    """Call on app shutdown."""

    global _channel, _chat_stub, _history_stub

    if _channel is not None:
        await _channel.close()

    _channel = _chat_stub = _history_stub = None


# ---------- Journal ----------

JOURNAL_FULL_TEXT_LIMIT = 20

def _journal_entry(item) -> dict:
    return {
        "id": item.id,
        "title": item.title,
        "content": item.content,
        "entry_date": item.entry_date,
        "mood": item.mood or None,
        "tags": list(item.tags),
    }


async def list_journal(
    user_id: str, query: str, date_from: str, date_to: str, limit: int, topic: bool = False,
    mood: int = 0, tag: str = "", space_id: str = "",
) -> dict:
    response = await _history_call("ListJournal", chat_pb2.ListJournalRequest(
        user_id=user_id, query=query, date_from=date_from, date_to=date_to, limit=limit, topic=topic,
        mood=mood, tag=tag, space_id=space_id,
    ))
    return {
        "items": [
            {
                "id": e.id, "title": e.title, "entry_date": e.entry_date, "preview": e.preview,
                "mood": e.mood or None, "tags": list(e.tags), "space_id": e.space_id,
                # Short lists carry the full text (the same limit as the chat service)
                **({"content": e.content} if limit <= JOURNAL_FULL_TEXT_LIMIT else {}),
            }
            for e in response.entries
        ],
        "total": response.total,
        "matched": response.matched,
    }


async def get_journal(user_id: str, entry_id: str) -> dict:
    request = chat_pb2.JournalEntryRequest(user_id=user_id, id=entry_id)
    return _journal_entry(await _history_call("GetJournal", request))


async def save_journal(
    user_id: str, entry_id: str, title: str, content: str, entry_date: str,
    mood: int = 0, tags: list[str] | None = None, space_id: str = "",
) -> dict:
    request = chat_pb2.JournalEntry(
        user_id=user_id, id=entry_id, title=title, content=content, entry_date=entry_date,
        mood=mood, tags=tags or [], space_id=space_id,
    )
    return _journal_entry(await _history_call("SaveJournal", request))


async def journal_days(user_id: str, date_from: str, date_to: str, space_id: str = "") -> list[dict]:
    response = await _history_call("JournalDays", chat_pb2.JournalDaysRequest(
        user_id=user_id, date_from=date_from, date_to=date_to, space_id=space_id,
    ))
    return [{"date": d.entry_date, "count": d.count, "mood": d.mood or None} for d in response.days]


async def delete_journal(user_id: str, entry_id: str) -> None:
    await _history_call("DeleteJournal", chat_pb2.JournalEntryRequest(user_id=user_id, id=entry_id))


# ---------- Number records (the Tracker) ----------

def _record(r) -> dict:
    return {
        "id": r.id, "amount": r.amount, "unit": r.unit, "category": r.category, "entry_date": r.entry_date,
        "list_id": r.list_id, "done": r.done,
        "sets": r.sets, "reps": r.reps, "weight": r.weight, "weight_unit": r.weight_unit, "minutes": r.minutes,
    }


def _list(item) -> dict:
    return {
        "id": item.id, "name": item.name, "kind": item.kind, "is_default": item.is_default, "count": item.count,
        "checklist": item.checklist, "space_id": item.space_id,
    }


async def list_records(
    user_id: str, date_from: str, date_to: str, category: str, limit: int, *, list_id: str = "",
) -> dict:
    response = await _history_call("ListRecords", chat_pb2.ListRecordsRequest(
        user_id=user_id, date_from=date_from, date_to=date_to, category=category, limit=limit, list_id=list_id,
    ))
    return {"items": [_record(r) for r in response.items], "total": response.total, "matched": response.matched}


async def spending_types(user_id: str, date_from: str, date_to: str) -> dict[str, str]:
    """The type of spending of each item saved in these dates, picked by the model from item names only."""

    response = await _history_call(
        "SpendingTypes", chat_pb2.SpendingTypesRequest(user_id=user_id, date_from=date_from, date_to=date_to),
        timeout=SPENDING_TYPES_TIMEOUT_SECONDS,
    )

    return {entry.item: entry.type for entry in response.types}


async def save_record(
    user_id: str, record_id: str, amount: str, unit: str, category: str, entry_date: str, *, list_id: str = "",
    sets: int = 0, reps: int = 0, weight: str = "", weight_unit: str = "", minutes: int = 0,
) -> dict:
    return _record(await _history_call("SaveRecord", chat_pb2.RecordItem(
        user_id=user_id, id=record_id, amount=amount, unit=unit, category=category, entry_date=entry_date,
        list_id=list_id, sets=sets, reps=reps, weight=weight, weight_unit=weight_unit, minutes=minutes,
    )))


async def set_record_done(user_id: str, record_id: str, done: bool) -> dict:
    return _record(await _history_call(
        "SetRecordDone", chat_pb2.SetRecordDoneRequest(user_id=user_id, id=record_id, done=done),
    ))


async def delete_record(user_id: str, record_id: str) -> bool:
    response = await _history_call("DeleteRecord", chat_pb2.RecordIdRequest(user_id=user_id, id=record_id))
    return response.deleted


async def record_totals(
    user_id: str, date_from: str, date_to: str, category: str, *, list_id: str = "",
) -> list[dict]:
    response = await _history_call("RecordTotals", chat_pb2.RecordTotalsRequest(
        user_id=user_id, date_from=date_from, date_to=date_to, category=category, list_id=list_id,
    ))
    return [{"category": t.category, "unit": t.unit, "total": t.total, "count": t.count} for t in response.totals]


async def record_units(user_id: str) -> list[str]:
    response = await _history_call("RecordUnits", chat_pb2.RecordUnitsRequest(user_id=user_id))
    return list(response.units)


async def tracker_lists(user_id: str, space_id: str = "") -> list[dict]:
    request = chat_pb2.ListTrackerListsRequest(user_id=user_id, space_id=space_id)
    response = await _history_call("ListTrackerLists", request)
    return [_list(item) for item in response.lists]


async def create_tracker_list(
    user_id: str, name: str, kind: str, *, checklist: bool = False, space_id: str = "",
) -> dict:
    return _list(await _history_call("CreateTrackerList", chat_pb2.TrackerListItem(
        user_id=user_id, name=name, kind=kind, checklist=checklist, space_id=space_id,
    )))


async def rename_tracker_list(user_id: str, list_id: str, name: str) -> dict:
    return _list(await _history_call(
        "RenameTrackerList", chat_pb2.TrackerListItem(user_id=user_id, id=list_id, name=name),
    ))


async def delete_tracker_list(user_id: str, list_id: str) -> bool:
    response = await _history_call("DeleteTrackerList", chat_pb2.RecordIdRequest(user_id=user_id, id=list_id))
    return response.deleted


async def clear_tracker_list(user_id: str, list_id: str) -> bool:
    response = await _history_call("ClearTrackerList", chat_pb2.RecordIdRequest(user_id=user_id, id=list_id))
    return response.deleted


async def summarize_journal(
    user_id: str, entry_id: str = "", date_from: str = "", date_to: str = "", topic: str = "",
    space_id: str = "",
) -> dict:
    response = await _history_call(
        "SummarizeJournal",
        chat_pb2.SummarizeJournalRequest(
            user_id=user_id, entry_id=entry_id, date_from=date_from, date_to=date_to, topic=topic,
            space_id=space_id,
        ),
        timeout=SUMMARY_TIMEOUT_SECONDS,
    )
    return {
        "text": response.text,
        "used": [{"id": e.id, "title": e.title, "entry_date": e.entry_date} for e in response.used],
        "matched": response.matched,
    }
