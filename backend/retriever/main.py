import asyncio
import hmac
import logging
import os
import uuid
from contextlib import aclosing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

import chat_pb2
import chat_pb2_grpc
import records_client
import records_pb2
import relay_hub
import relay_pb2_grpc
import study_ask
import temporary_chat
import study_gen
import study_guide
import study_quiz
import study_typed

import facts
import facts_repo
import llm_client
import journal_repo
import spending_types
import tracker_budget
import tracker_lists
import chat_spaces
import tracker_parse
import tracker_repo
import tracker_tick
import tracker_workout
import user_erase
import journal_search
import repository
import rerank
import summary
from crypto import check_configured
from database import prepare_schema
from embeddings import warm_up
from facts_store import create_facts_collection, delete_fact_points
import doc_summary
from qdrant_store import create_collection, delete_conversation_points
from repository import ConversationNotFound, InvalidCursor
from retrieval import strip_hidden_characters
from service_auth import require_service_token
from turn import (
    DOC_FIELDS,
    WEB_FIELDS,
    BudgetShown,
    Context,
    DocumentNotFound,
    DocumentNotReady,
    Done,
    FactsProposed,
    MessageNotFound,
    ProposalNotFound,
    Token,
    TurnInProgress,
    answer_id_for,
    resolve_proposal,
    run_turn,
    search_memories,
    set_message_forgotten,
    summarize_journal,
)
from common import metrics, resilience
from common.log import set_request_id, setup_logging


logger = logging.getLogger(__name__)

PORT = int(os.getenv("CHAT_SERVICE_PORT", "50051"))

# Which network interface to listen on. The default is this machine only.
# In Docker (or when the orchestrator runs on another machine) set it to
# 0.0.0.0 AND turn on TLS and the service token below.
BIND_HOST = os.getenv("CHAT_BIND_HOST", "127.0.0.1")

# Optional TLS (all three are file paths). Without CHAT_TLS_CERT the port is
# plain text, which is only acceptable on a trusted internal network.
TLS_CERT = os.getenv("CHAT_TLS_CERT")
TLS_KEY = os.getenv("CHAT_TLS_KEY")
# If set, callers must also present a certificate signed by this CA (mTLS)
TLS_CLIENT_CA = os.getenv("CHAT_TLS_CLIENT_CA")

# Shared secret the orchestrator sends with every call. The service trusts the
# user_id it is given, so only callers that know this secret may talk to it.
SERVICE_TOKEN = os.getenv("CHAT_SERVICE_TOKEN") or None

# Development only: start without a token (allowed only on this machine)
ALLOW_NO_AUTH = os.getenv("CHAT_ALLOW_NO_AUTH", "").lower() == "true"

# Longest question accepted (the website cuts at the same length). Checked
# here too, because this service must not trust whoever calls it.
MAX_QUERY_CHARS = int(os.getenv("MAX_QUERY_CHARS", "4000"))

# Most documents one question may search. Checked here too, because this
# service must not trust whoever calls it.
MAX_DOCUMENT_IDS = 5

# ---------- Converting between our data and protobuf ----------

ROLES = {
    "user": chat_pb2.ROLE_USER,
    "assistant": chat_pb2.ROLE_ASSISTANT,
}


def to_timestamp(value: datetime | str | None) -> Timestamp:
    """SQLite gives UTC times without a label; Qdrant payloads hold ISO text."""

    stamp = Timestamp()

    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return stamp

    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)

        stamp.FromDatetime(value)

    return stamp


def to_retrieved_message(item: dict) -> chat_pb2.RetrievedMessage:
    payload = item.get("payload") or {}

    # Only document chunks have these. protobuf does not accept None, and an
    # empty document_id means "a past chat message".
    return chat_pb2.RetrievedMessage(
        id=item["id"],
        similarity=item["score"],
        role=ROLES.get(payload.get("role"), chat_pb2.ROLE_UNSPECIFIED),
        content=payload.get("content", ""),
        created_at=to_timestamp(payload.get("timestamp")),
        document_id=payload.get("document_id") or "",
        filename=payload.get("filename") or "",
        chunk_index=payload.get("chunk_index") or 0,
        section_title=payload.get("section_title") or "",
        page=payload.get("page") or 0,
        chunk_type=payload.get("chunk_type") or "",
        url=payload.get("url") or "",
        source_kind=payload.get("source_kind") or "",
        web_query=payload.get("web_query") or "",
    )


# ---------- Who may call this service ----------

# CallLogInterceptor, ServiceTokenInterceptor and server_interceptors: common/grpc_server.py
from common.grpc_server import (  # noqa: E402,F401
    CallLogInterceptor, ServiceTokenInterceptor, server_interceptors,
)
from common import grpc_server  # noqa: E402


def add_port(server: grpc.aio.Server) -> None:
    grpc_server.add_port(server, BIND_HOST, PORT, TLS_CERT, TLS_KEY, TLS_CLIENT_CA, "CHAT")


async def checked_space(value: str, context) -> str:
    """A space's id, or "" for none. Whether it is the user's is checked by the orchestrator; here a wrong
    one can only ever match the user's own rows."""

    try:
        return str(uuid.UUID(value)) if value else ""
    except ValueError:
        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "space_id must be a UUID")


def saved_context(items: list[dict]) -> list[dict]:
    """Saved related messages, in the shape to_retrieved_message reads."""

    results = []

    for item in items:
        if not isinstance(item, dict):
            continue

        payload = {
            "role": item.get("role"),
            "content": item.get("content", ""),
            "timestamp": item.get("timestamp"),
        }

        # Document chunks keep their file name and part, so the sources of an
        # old answer still show after a reload
        if item.get("document_id"):
            for key in DOC_FIELDS:
                payload[key] = item.get(key)
        elif item.get("url"):
            for key in WEB_FIELDS:
                payload[key] = item.get(key)

        results.append({
            "id": item.get("id", ""),
            "score": item.get("score", 0.0),
            "payload": payload,
        })

    return results


# ---------- Chat ----------

class ChatServicer(chat_pb2_grpc.ChatServiceServicer):

    async def Chat(self, request, context):
        # Hidden characters are removed BEFORE the question is saved or sent
        # to the model, so they can never carry instructions.
        query = strip_hidden_characters(request.query).strip()

        if (
            not request.user_id
            or not request.conversation_id
            or not query
        ):
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "user_id, conversation_id and query are required",
            )

        if len(query) > MAX_QUERY_CHARS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"query must be at most {MAX_QUERY_CHARS} characters",
            )

        # The idempotency key: the id the browser chose for this question.
        # Same id + same text again = the saved answer is sent back.
        extra = {}

        if request.user_message_id:
            try:
                extra["user_message_id"] = str(uuid.UUID(request.user_message_id))
            except ValueError:
                await context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    "user_message_id must be a UUID",
                )

        # The documents to search besides the chat: at most 5, each a UUID.
        # Written in one canonical form, so the same document is never
        # searched twice.
        document_ids = list(dict.fromkeys(request.document_ids))

        if len(document_ids) > MAX_DOCUMENT_IDS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"at most {MAX_DOCUMENT_IDS} documents can be searched at once",
            )

        try:
            document_ids = list(
                dict.fromkeys(str(uuid.UUID(value)) for value in document_ids)
            )
        except ValueError:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "document_ids must be UUIDs",
            )

        # Only the two known values; anything else is a refused request
        if request.web_mode not in ("", "off", "auto", "always"):
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "unknown web_mode"
            )

        if request.web_mode in ("auto", "always"):
            extra["web_mode"] = request.web_mode

        if request.time_zone:
            extra["time_zone"] = request.time_zone[:64]

        if request.space_id:
            extra["space_id"] = await checked_space(request.space_id, context)

        try:
            async with aclosing(
                temporary_chat.run(
                    request.user_id, request.conversation_id, query, extra.get("user_message_id", ""), document_ids,
                )
                if request.temporary else
                run_turn(
                    request.user_id,
                    request.conversation_id,
                    query,
                    regenerate=request.regenerate,
                    document_ids=document_ids,
                    **extra,
                )
            ) as events:
                async for event in events:
                    if isinstance(event, Context):
                        yield chat_pb2.ChatEvent(
                            context=chat_pb2.Context(
                                messages=[to_retrieved_message(r) for r in event.results]
                            )
                        )

                    elif isinstance(event, Token):
                        yield chat_pb2.ChatEvent(
                            token=chat_pb2.Token(text=event.text)
                        )

                    elif isinstance(event, Done):
                        yield chat_pb2.ChatEvent(
                            done=chat_pb2.Done(
                                user_message_id=event.user_message_id,
                                assistant_message_id=event.assistant_message_id,
                                answer=event.answer,
                            )
                        )

                    elif isinstance(event, BudgetShown):
                        yield chat_pb2.ChatEvent(
                            budget_card=chat_pb2.BudgetShown(
                                assistant_message_id=event.assistant_message_id,
                                card=to_budget_card(event.card),
                            )
                        )

                    elif isinstance(event, FactsProposed):
                        yield chat_pb2.ChatEvent(
                            facts_proposed=chat_pb2.FactsProposed(
                                proposal=to_proposal({
                                    "thread_id": event.thread_id,
                                    "conversation_id": request.conversation_id,
                                    "message_id": event.user_message_id,
                                    "items": event.items,
                                    "created_at": datetime.now(timezone.utc),
                                })
                            )
                        )

        except TurnInProgress:
            await context.abort(
                grpc.StatusCode.ABORTED,
                "This message is already being answered.",
            )

        except ConversationNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Conversation not found.")

        except DocumentNotFound:
            # The orchestrator tells this apart from a missing chat by the
            # text, which starts with "Document"
            await context.abort(grpc.StatusCode.NOT_FOUND, "Document not found.")

        except DocumentNotReady:
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                "Document is still being processed.",
            )

        except resilience.ProviderBusy:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                "The language model is busy. Try again shortly.",
            )

        except resilience.CircuitOpen:
            # Groq keeps failing: the call was refused at once (common.resilience)
            await context.abort(
                grpc.StatusCode.UNAVAILABLE,
                "The language model is not answering right now. Try again in a moment.",
            )

        except llm_client.LLMStatusError as error:
            if error.status_code == 429:
                await context.abort(
                    grpc.StatusCode.RESOURCE_EXHAUSTED,
                    "The language model is busy. Try again shortly.",
                )

            logger.error("Chat turn failed: the model answered %s", error.status_code)
            await context.abort(grpc.StatusCode.INTERNAL, "Internal error.")

        except llm_client.LLMTimeoutError:
            await context.abort(
                grpc.StatusCode.DEADLINE_EXCEEDED,
                "The language model took too long to answer.",
            )

        except llm_client.LLMConnectionError:
            await context.abort(
                grpc.StatusCode.UNAVAILABLE,
                "Could not reach the language model.",
            )

        except Exception:
            logger.exception("Chat turn failed")
            await context.abort(grpc.StatusCode.INTERNAL, "Internal error.")


# ---------- History ----------

class HistoryServicer(chat_pb2_grpc.HistoryServiceServicer):

    async def ListConversations(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        space_id = await checked_space(request.space_id, context)

        try:
            items, next_cursor = await asyncio.to_thread(
                repository.list_conversations,
                request.user_id,
                request.page_size or 20,
                request.page_token or None,
                space_id,
            )

        except InvalidCursor:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid cursor.")

        return chat_pb2.ListConversationsResponse(
            conversations=[
                chat_pb2.Conversation(
                    id=item["id"],
                    title=item["title"],
                    created_at=to_timestamp(item["created_at"]),
                    updated_at=to_timestamp(item["updated_at"]),
                    continued_from=item.get("continued_from", ""),
                    continued_to=item.get("continued_to", ""),
                    space_id=item["space_id"],
                )
                for item in items
            ],
            next_page_token=next_cursor or "",
        )

    async def ListMessages(self, request, context):
        if not request.user_id or not request.conversation_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "user_id and conversation_id are required",
            )

        try:
            items, next_cursor = await asyncio.to_thread(
                repository.list_messages,
                request.user_id,
                request.conversation_id,
                request.page_size or 30,
                request.page_token or None,
            )

        except ConversationNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Conversation not found.")

        except InvalidCursor:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid cursor.")

        # Facts waiting for approval are shown on the answer to their question
        waiting = await asyncio.to_thread(
            facts_repo.proposals_for_messages,
            request.user_id,
            [item["id"] for item in items if item["role"] == "user"],
        )
        by_answer = {answer_id_for(message_id): p for message_id, p in waiting.items()}

        continued_from, continued_to = await asyncio.to_thread(
            repository.continuation_links, request.user_id, request.conversation_id
        )

        return chat_pb2.ListMessagesResponse(
            continued_from=continued_from,
            continued_to=continued_to,
            messages=[
                chat_pb2.Message(
                    id=item["id"],
                    role=ROLES.get(item["role"], chat_pb2.ROLE_UNSPECIFIED),
                    content=item["content"],
                    created_at=to_timestamp(item["created_at"]),
                    context=[
                        to_retrieved_message(saved_item)
                        for saved_item in saved_context(item["context"])
                    ],
                    forgotten=item["forgotten"],
                    attachments=[
                        chat_pb2.Attachment(
                            document_id=str(entry.get("document_id", "")),
                            filename=str(entry.get("filename", "")),
                        )
                        for entry in item.get("attachments") or []
                        if isinstance(entry, dict)
                    ],
                    proposal=(
                        to_proposal(by_answer[item["id"]]) if item["id"] in by_answer else None
                    ),
                    cards=[to_budget_card(card) for card in item.get("cards") or [] if isinstance(card, dict)],
                )
                for item in items
            ],
            next_page_token=next_cursor or "",
        )

    async def ContinueConversation(self, request, context):
        if not request.user_id or not request.conversation_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "user_id and conversation_id are required",
            )

        try:
            # Already continued (or not this user's chat): no model call
            existing = await asyncio.to_thread(
                repository.existing_continuation,
                request.user_id,
                request.conversation_id,
            )

            if existing is None:
                try:
                    text = await summary.build_carried_summary(request.conversation_id)
                except summary.SummaryError as error:
                    logger.warning("Could not summarize a chat to continue it (%s)", error)
                    await context.abort(
                        grpc.StatusCode.UNAVAILABLE, "Could not summarize the chat."
                    )

                existing = await asyncio.to_thread(
                    repository.continue_conversation,
                    request.user_id,
                    request.conversation_id,
                    str(uuid.uuid4()),
                    text,
                )

        except ConversationNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Conversation not found.")

        return chat_pb2.ContinueReply(conversation_id=existing[0], title=existing[1])

    async def MoveConversation(self, request, context):
        if not request.user_id or not request.conversation_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "user_id and conversation_id are required"
            )

        space_id = await checked_space(request.space_id, context)

        try:
            moved = await asyncio.to_thread(
                chat_spaces.move, request.user_id, request.conversation_id, space_id
            )
        except Exception:
            logger.exception("Could not move a chat to a space")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not reach the search index.")

        if not moved:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Conversation not found.")

        return chat_pb2.MoveConversationResponse()

    async def ForgetTemporary(self, request, context):
        if not request.user_id or not request.conversation_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and conversation_id are required")

        temporary_chat.forget(request.user_id, request.conversation_id)

        return chat_pb2.ForgetTemporaryResponse()

    async def ClearSpace(self, request, context):
        if not request.user_id or not request.space_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and space_id are required")

        space_id = await checked_space(request.space_id, context)

        try:
            await asyncio.to_thread(chat_spaces.clear, request.user_id, space_id)
        except Exception:
            logger.exception("Could not take the chats out of a space")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not reach the search index.")

        return chat_pb2.ClearSpaceResponse()

    async def DeleteConversation(self, request, context):
        if not request.user_id or not request.conversation_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "user_id and conversation_id are required",
            )

        try:
            owned = await asyncio.to_thread(
                repository.owns_conversation,
                request.user_id,
                request.conversation_id,
            )

            if not owned:
                raise ConversationNotFound(request.conversation_id)

            # Search index first. If it fails nothing is deleted and the user
            # can simply try again; the other order could leave a chat's text
            # in the index with no way to reach it.
            try:
                await asyncio.to_thread(
                    delete_conversation_points,
                    request.user_id,
                    request.conversation_id,
                )
                # Facts taken only from this chat go with it
                message_ids = await asyncio.to_thread(
                    repository.conversation_message_ids,
                    request.user_id,
                    request.conversation_id,
                )
                await asyncio.to_thread(
                    delete_fact_points,
                    await asyncio.to_thread(facts_repo.orphaned_by, message_ids),
                )
            except Exception:
                logger.exception("Could not delete the chat from the search index")
                await context.abort(
                    grpc.StatusCode.UNAVAILABLE,
                    "Could not reach the search index.",
                )

            await asyncio.to_thread(
                repository.delete_conversation,
                request.user_id,
                request.conversation_id,
            )

        except ConversationNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Conversation not found.")

        return chat_pb2.DeleteConversationResponse()


    async def ListMemories(self, request, context):
        if not request.user_id or len(request.search) > MAX_QUERY_CHARS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "user_id is required and the search must not be too long",
            )

        next_cursor = None

        try:
            search = strip_hidden_characters(request.search).strip()

            if search:
                items = await search_memories(request.user_id, search)
            else:
                items, next_cursor = await asyncio.to_thread(
                    repository.list_memories,
                    request.user_id,
                    min(request.page_size or 20, 100),
                    request.page_token or None,
                )

        except InvalidCursor:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid cursor.")

        except Exception:
            logger.exception("Could not read the memories")
            await context.abort(
                grpc.StatusCode.UNAVAILABLE, "Could not read the memories."
            )

        return chat_pb2.ListMemoriesResponse(
            memories=[
                chat_pb2.Memory(
                    **{**item, "created_at": to_timestamp(item["created_at"])}
                )
                for item in items
            ],
            next_page_token=next_cursor or "",
        )

    async def EraseUser(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        try:
            await asyncio.to_thread(user_erase.erase_stored, request.user_id)
        except Exception:
            logger.exception("Could not erase a user")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not erase the user.")

        user_erase.forget_kept(request.user_id)

        return chat_pb2.EraseUserResponse()

    async def EraseDocument(self, request, context):
        if not request.user_id or not request.document_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "user_id and document_id are required"
            )

        try:
            changed = await asyncio.to_thread(
                repository.erase_document, request.user_id, request.document_id
            )
        except Exception:
            logger.exception("Could not erase the document from the chats")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not erase the document.")

        # The study questions made from it go with it. With records away this fails, the document stays
        # and the delete can be tried again (everything above and here is safe to repeat).
        try:
            await asyncio.to_thread(
                records_client.call, "DeleteStudyCardsForDocument",
                records_pb2.DeleteStudyCardsForDocumentRequest(user_id=request.user_id, document_id=request.document_id),
            )
        except (records_client.RecordsUnavailable, records_client.RecordsError):
            logger.warning("Could not delete the study cards of a document")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not erase the document.")

        for kept in (doc_summary, study_gen, study_guide):
            kept.forget(request.user_id, request.document_id)

        return chat_pb2.EraseDocumentResponse(messages=changed)

    async def GenerateStudyCards(self, request, context):
        ids = list(dict.fromkeys(i for i in (request.document_ids or [request.document_id]) if i))

        if not request.user_id or not 1 <= len(ids) <= MAX_DOCUMENT_IDS:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and 1 to 5 documents are required")

        try:
            result = await study_gen.generate(request.user_id, ids, request.count, request.today)
        except study_gen.NoText:
            await context.abort(grpc.StatusCode.NOT_FOUND, "There is not enough text in these documents.")
        except study_gen.NoCards:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Could not make flashcards from these notes.")
        except records_client.RecordsUnavailable:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Your study cards could not be saved just now.")
        except records_client.RecordsError as error:
            await context.abort(error.code, str(error))
        except Exception as error:  # the model: a stopped or limited service must not look like a bug
            logger.warning("Study cards could not be made (%s)", type(error).__name__)
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Flashcards could not be made just now.")

        return chat_pb2.GenerateStudyCardsResponse(
            saved=result["saved"], skipped=result["skipped"],
            document_name=result["document_names"][0], document_names=result["document_names"],
        )

    async def _study_run(self, request, context, work, what: str):
        """Runs `work(document ids)` for StudyQuiz and StudyGuide, with their failures as plain gRPC errors."""

        ids = list(dict.fromkeys(i for i in request.document_ids if i))

        if not request.user_id or not 1 <= len(ids) <= MAX_DOCUMENT_IDS:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and 1 to 5 documents are required")

        try:
            return await work(ids)
        except study_gen.NoText:
            await context.abort(grpc.StatusCode.NOT_FOUND, "There is not enough text in these documents.")
        except study_gen.NoCards:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, f"Could not make a {what} from these notes.")
        except Exception as error:  # the model: a stopped or limited service must not look like a bug
            logger.warning("A study %s could not be made (%s)", what, type(error).__name__)
            await context.abort(grpc.StatusCode.UNAVAILABLE, f"The {what} could not be made just now.")

    async def StudyQuiz(self, request, context):
        kind = request.kind or "choice"

        if kind not in study_quiz.KINDS:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Unknown kind of quiz.")

        questions = await self._study_run(
            request, context, lambda ids: study_quiz.make(request.user_id, ids, request.count, kind), "quiz",
        )

        return chat_pb2.StudyQuizResponse(
            questions=[chat_pb2.QuizQuestion(**{**item, "page": item["page"] or 0}) for item in questions],
        )

    async def StudyMark(self, request, context):
        points, answer = list(request.points), request.answer.strip()

        if (
            not request.user_id or not request.question.strip() or not 1 <= len(points) <= study_typed.MAX_POINTS
            or not all(point.strip() for point in points) or not 1 <= len(answer) <= study_typed.MAX_TYPED_CHARS
        ):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "That answer is not valid.")

        try:
            there = await study_typed.mark(request.question, points, answer)
        except Exception as error:
            logger.warning("A short answer could not be marked (%s)", type(error).__name__)
            await context.abort(grpc.StatusCode.UNAVAILABLE, "The answer could not be marked just now.")

        return chat_pb2.StudyMarkResponse(there=there)

    async def StudyGuide(self, request, context):
        made = await self._study_run(request, context, lambda ids: study_guide.make(request.user_id, ids), "guide")

        return chat_pb2.StudyGuideResponse(
            guide=made["guide"], sources=[to_retrieved_message(item) for item in made["sources"]],
            document_names=made["document_names"], partial=made["partial"],
        )

    async def StudyAsk(self, request, context):
        ids = list(dict.fromkeys(i for i in request.document_ids if i))
        question = request.question.strip()

        if (
            not request.user_id
            or not 1 <= len(question) <= study_ask.MAX_QUESTION_CHARS
            or not 1 <= len(ids) <= MAX_DOCUMENT_IDS
            or request.extra not in study_ask.EXTRAS
            or (request.only_extra and not request.extra)
        ):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "That question is not valid.")

        try:
            found = await study_ask.ask(
                request.user_id, question, ids, request.extra, request.only_extra,
                [(turn.question, turn.answer) for turn in request.earlier],
            )
        except study_ask.NotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Document not found.")
        except study_ask.NotReady:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "A document is still being prepared.")
        except Exception as error:  # the search or the model: a stopped or limited service must not look like a bug
            logger.warning("A study question could not be answered (%s)", type(error).__name__)
            await context.abort(grpc.StatusCode.UNAVAILABLE, "The question could not be answered just now.")

        return chat_pb2.StudyAskResponse(
            covered=found["covered"], answer=found["answer"],
            sources=[to_retrieved_message(item) for item in found["sources"]],
            extra=found["extra"], extra_kind=found["extra_kind"],
            extra_sources=[to_retrieved_message(item) for item in found["extra_sources"]],
        )

    async def SetMessageForgotten(self, request, context):
        if not request.user_id or not request.conversation_id or not request.message_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "user_id, conversation_id and message_id are required",
            )

        try:
            ids = await set_message_forgotten(
                request.user_id,
                request.conversation_id,
                request.message_id,
                request.forgotten,
            )

        except (ConversationNotFound, MessageNotFound):
            await context.abort(grpc.StatusCode.NOT_FOUND, "Message not found.")

        except Exception:
            logger.exception("Could not change what is remembered")
            await context.abort(
                grpc.StatusCode.UNAVAILABLE, "Could not change what is remembered."
            )

        return chat_pb2.SetMessageForgottenResponse(message_ids=ids)

    # ---------- Facts ----------

    async def ListFacts(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        items = await asyncio.to_thread(facts_repo.list_facts, request.user_id)
        waiting = await asyncio.to_thread(facts_repo.list_proposals, request.user_id)

        return chat_pb2.ListFactsResponse(
            facts=[to_fact(item) for item in items],
            proposals=[to_proposal(item) for item in waiting],
        )

    async def ResolveFactProposal(self, request, context):
        if not request.user_id or not request.thread_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "user_id and thread_id are required"
            )

        # Lengths are checked per kind when saving (facts and entries differ)
        decisions = [
            {
                "index": d.index,
                "approve": d.approve,
                "text": strip_hidden_characters(d.text or "")[: journal_repo.MAX_CHAT_ENTRY_CHARS + 1],
                "title": strip_hidden_characters(d.title or "")[: journal_repo.MAX_TITLE_CHARS],
                "date": d.date[:10],
                "amount": d.amount[:20],
                "unit": d.unit[:tracker_parse.MAX_UNIT_CHARS],
                "category": d.category[:tracker_parse.MAX_CATEGORY_CHARS],
                "list_id": d.list_id[:36],
                "sets": d.sets[:5],
                "reps": d.reps[:5],
                "weight": d.weight[:10],
                "weight_unit": d.weight_unit[:10],
                "minutes": d.minutes[:5],
                "time": d.time[:5],
            }
            for d in request.decisions[:20]
        ]

        try:
            result = await resolve_proposal(request.user_id, request.thread_id, decisions)
        except ProposalNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Proposal not found.")
        except Exception:
            logger.exception("Could not save the approved facts")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not save the facts.")

        return chat_pb2.ResolveFactProposalResponse(
            remembered=result["remembered"], journaled=result["journaled"], recorded=result["recorded"],
            cards=await _budget_cards_after_save(request.user_id, result),
            reminded=result["reminded"], reminder_problem=result["reminder_problem"],
        )

    async def GetBudgetStatus(self, request, context):
        if not request.user_id or not request.list_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and list_id are required")

        card = await asyncio.to_thread(tracker_budget.snapshot, request.user_id, request.list_id)

        if card is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Budget not found.")

        return to_budget_card(card)

    async def TickBudgetItem(self, request, context):
        if not request.user_id or not request.conversation_id or not request.record_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "user_id, conversation_id and record_id are required"
            )

        amount = None

        if request.amount:
            try:
                amount = Decimal(request.amount.strip().replace(",", ""))
            except InvalidOperation:
                amount = None

            if amount is None or not amount.is_finite() or not 0 < amount < Decimal("1e12"):
                await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid amount.")

        # Not the user's chat, record or list: the same answer as for one that does not exist
        if not await asyncio.to_thread(repository.owns_conversation, request.user_id, request.conversation_id):
            await context.abort(grpc.StatusCode.NOT_FOUND, "Chat not found.")

        record = await asyncio.to_thread(tracker_repo.get_record, request.user_id, request.record_id)
        lists = await asyncio.to_thread(tracker_lists.existing, request.user_id)
        entry = next((e for e in lists if record and e["id"] == record["list_id"]), None)

        if record is None or entry is None or not entry.get("budget") or not entry.get("checklist"):
            await context.abort(grpc.StatusCode.NOT_FOUND, "Item not found.")

        list_id = record["list_id"]

        if request.done == record["done"] and amount is None:
            card = await asyncio.to_thread(tracker_budget.snapshot, request.user_id, list_id)

            return chat_pb2.TickBudgetResponse(card=to_budget_card(card) if card else None)

        unit = _record_text(request.unit, tracker_parse.MAX_UNIT_CHARS) or None
        text, _ = await asyncio.to_thread(
            tracker_tick.apply, request.user_id, [record], request.done, amount if request.done else None, unit,
        )
        after = await asyncio.to_thread(tracker_repo.get_record, request.user_id, request.record_id)
        card = await asyncio.to_thread(tracker_budget.snapshot, request.user_id, list_id)
        shown = to_budget_card(card) if card else None

        if after is None or after["done"] != request.done:
            # Not changed: an item with no price yet. The card asks for it; nothing is added to the chat.
            return chat_pb2.TickBudgetResponse(text=text, card=shown)

        message_id = await asyncio.to_thread(repository.add_message, request.conversation_id, "assistant", text)

        if card:
            await asyncio.to_thread(repository.add_card, message_id, card)

        return chat_pb2.TickBudgetResponse(message_id=message_id, text=text, card=shown)

    async def ListJournal(self, request, context):
        try:
            date_from = date.fromisoformat(request.date_from) if request.date_from else None
            date_to = date.fromisoformat(request.date_to) if request.date_to else None
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        limit = max(1, min(request.limit or 5, journal_repo.MAX_ENTRIES_PER_USER))
        mood = request.mood if 1 <= request.mood <= 5 else 0
        tag = " ".join(strip_hidden_characters(request.tag or "").split())[: journal_repo.MAX_TAG_CHARS]
        space_id = await checked_space(request.space_id, context)

        if request.topic:
            wide = journal_repo.MAX_ENTRIES_PER_USER if (mood or tag) else limit

            try:
                found = await journal_search.search(
                    request.user_id, request.query, date_from, date_to, wide, space_id=space_id,
                )
            except journal_search.SearchUnavailable:
                await context.abort(grpc.StatusCode.UNAVAILABLE, "Topic search is unavailable.")

            if mood or tag:
                # A search by meaning, narrowed afterwards to the mood or tag
                wanted = tag.lstrip("#").lower()
                kept = [
                    i for i in found["items"]
                    if (not mood or i.get("mood") == mood) and (not wanted or wanted in i.get("tags", []))
                ]
                found = {"items": kept[:limit], "total": found["total"], "matched": len(kept)}
        else:
            found = await asyncio.to_thread(
                journal_repo.list_entries, request.user_id, request.query, date_from, date_to, limit,
                mood, tag, space_id,
            )
        return chat_pb2.ListJournalResponse(
            entries=[to_journal_entry(item) for item in found["items"]],
            total=found["total"],
            matched=found["matched"],
        )

    async def GetJournal(self, request, context):
        try:
            item = await asyncio.to_thread(journal_repo.get_entry, request.user_id, request.id)
        except journal_repo.EntryNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Entry not found.")

        return to_journal_entry(item)

    async def SaveJournal(self, request, context):
        if not request.user_id or not request.id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and id are required")

        space_id = await checked_space(request.space_id, context)

        try:
            item = await asyncio.to_thread(
                journal_repo.save_entry, request.user_id, request.id, request.title,
                request.content, date.fromisoformat(request.entry_date),
                request.mood, list(request.tags), space_id,
            )
        except journal_repo.EntryNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Entry not found.")
        except journal_repo.TooManyEntries:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"You can keep at most {journal_repo.MAX_ENTRIES_PER_USER} journal entries.",
            )
        except ValueError:  # also InvalidEntry
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The entry or its date is not valid.")

        journal_search.index_later(request.user_id)
        return to_journal_entry(item)

    async def DeleteJournal(self, request, context):
        if not await asyncio.to_thread(journal_repo.delete_entry, request.user_id, request.id):
            await context.abort(grpc.StatusCode.NOT_FOUND, "Entry not found.")

        return chat_pb2.DeleteJournalResponse()

    async def JournalDays(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        try:
            first = date.fromisoformat(request.date_from)
            last = date.fromisoformat(request.date_to)
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        space_id = await checked_space(request.space_id, context)
        days = await asyncio.to_thread(journal_repo.day_summaries, request.user_id, first, last, space_id)
        return chat_pb2.JournalDaysResponse(days=[
            chat_pb2.JournalDay(entry_date=d["entry_date"].isoformat(), count=d["count"], mood=d["mood"])
            for d in days
        ])

    async def SummarizeJournal(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        try:
            date_from = date.fromisoformat(request.date_from) if request.date_from else None
            date_to = date.fromisoformat(request.date_to) if request.date_to else None
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        space_id = await checked_space(request.space_id, context)

        try:
            done = await summarize_journal(
                request.user_id, entry_id=request.entry_id, date_from=date_from,
                date_to=date_to, topic=strip_hidden_characters(request.topic or "")[:100],
                space_id=space_id,
            )
        except journal_repo.EntryNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Entry not found.")
        except journal_search.SearchUnavailable:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Topic search is unavailable.")
        except Exception as error:
            # Only the type: a message can hold journal text
            logger.error("Journal summary failed: %s", type(error).__name__)
            await context.abort(grpc.StatusCode.UNAVAILABLE, "The summary could not be written just now.")

        return chat_pb2.SummarizeJournalResponse(
            text=done["text"],
            used=[
                chat_pb2.SummaryEntry(id=e["id"], title=e["title"], entry_date=e["entry_date"].isoformat())
                for e in done["used"]
            ],
            matched=done["matched"],
        )

    # ---------- Number records (the Tracker) ----------

    async def ListRecords(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        try:
            first = date.fromisoformat(request.date_from) if request.date_from else None
            last = date.fromisoformat(request.date_to) if request.date_to else None
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        found = await asyncio.to_thread(
            tracker_repo.list_records, request.user_id, first, last,
            _record_text(request.category, tracker_parse.MAX_CATEGORY_CHARS) or None,
            max(1, min(request.limit or 50, 1000)),
            list_id=request.list_id or None,
        )

        return chat_pb2.ListRecordsResponse(
            items=[_record_item(record) for record in found["items"]],
            total=found["total"], matched=found["matched"],
        )

    async def SpendingTypes(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        try:
            first, last = date.fromisoformat(request.date_from), date.fromisoformat(request.date_to)
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        try:
            types = await spending_types.types_for(request.user_id, first, last)
        except Exception as error:  # only the type: a message can hold what the user saved
            logger.warning("Spending could not be sorted (%s)", type(error).__name__)
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Spending could not be sorted just now.")

        return chat_pb2.SpendingTypesResponse(types=[chat_pb2.SpendingType(item=k, type=v) for k, v in types.items()])

    async def SaveRecord(self, request, context):
        """Create a record under the browser's id, or change the one the user already has."""

        try:
            record_id = str(uuid.UUID(request.id))
        except ValueError:
            record_id = ""

        target = await asyncio.to_thread(tracker_lists.get_list, request.user_id, request.list_id) if request.list_id else None

        if request.list_id and target is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        # Details (sets, reps, weight, minutes) belong to workout lists; any list that may hold a
        # record with no amount: a checklist item with no price yet, a workout with details
        is_workout = bool(target and target["kind"] == "workout")
        detail = tracker_workout.clean({
            "sets": request.sets or None, "reps": request.reps or None, "weight": request.weight or None,
            "weight_unit": request.weight_unit, "minutes": request.minutes or None,
        })
        asked = bool(request.sets or request.reps or request.weight or request.minutes)
        amount = tracker_parse.check_amount(
            request.amount, allow_zero=bool(target and target["checklist"]) or (is_workout and bool(detail)),
        )
        category = _record_text(request.category, tracker_parse.MAX_CATEGORY_CHARS)
        unit = _record_text(request.unit, tracker_parse.MAX_UNIT_CHARS)
        day = _record_day(request.entry_date)

        if not request.user_id or not record_id or amount is None or not category or unit is None or day is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The record is not valid.")

        if asked and (not is_workout or len(detail) < sum(bool(v) for v in (
            request.sets, request.reps, request.weight, request.minutes,
        ))):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The workout details are not valid.")

        try:
            saved = await asyncio.to_thread(
                tracker_repo.save_record, request.user_id, record_id, amount, unit, category, day, "", "",
                replace=True, list_id=request.list_id or None, detail=detail or None, explain=True,
            )
        except tracker_repo.RecordRefused as refused:
            await context.abort(refused.code, refused.message)

        if not saved:
            held = await asyncio.to_thread(tracker_repo.list_records, request.user_id, None, None, None, 0)

            if held["total"] >= tracker_repo.MAX_RECORDS_PER_USER:
                await context.abort(
                    grpc.StatusCode.RESOURCE_EXHAUSTED,
                    f"You can keep at most {tracker_repo.MAX_RECORDS_PER_USER} records.",
                )

            # The id belongs to someone else: say the same as for an id that does not exist
            await context.abort(grpc.StatusCode.NOT_FOUND, "Record not found.")

        return _record_item({
            "id": record_id, "amount": amount, "unit": unit, "category": category, "date": day,
            "list_id": request.list_id, "detail": detail,
        })

    async def DeleteRecord(self, request, context):
        if not request.user_id or not request.id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and id are required")

        deleted = await asyncio.to_thread(tracker_repo.delete_record, request.user_id, request.id)

        return chat_pb2.DeleteRecordResponse(deleted=deleted)

    async def SetRecordDone(self, request, context):
        if not request.user_id or not request.id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and id are required")

        found = await asyncio.to_thread(tracker_repo.set_done, request.user_id, request.id, request.done)

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Record not found.")

        return _record_item(found)

    async def RecordTotals(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        try:
            first = date.fromisoformat(request.date_from)
            last = date.fromisoformat(request.date_to)
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        rows = await asyncio.to_thread(
            tracker_repo.totals, request.user_id, first, last,
            _record_text(request.category, tracker_parse.MAX_CATEGORY_CHARS) or None,
            list_id=request.list_id or None,
        )

        return chat_pb2.RecordTotalsResponse(totals=[
            chat_pb2.RecordTotal(category=r["category"], unit=r["unit"], total=_plain_number(r["total"]), count=r["count"])
            for r in rows
        ])

    async def RecordUnits(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        return chat_pb2.RecordUnitsResponse(units=await asyncio.to_thread(tracker_repo.units, request.user_id))

    # ---------- The tracker's named lists ----------

    async def ListTrackerLists(self, request, context):
        if not request.user_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required")

        space_id = await checked_space(request.space_id, context)
        found = await asyncio.to_thread(tracker_lists.all_lists, request.user_id, space_id)

        return chat_pb2.ListTrackerListsResponse(lists=[_list_item(request.user_id, item) for item in found])

    async def CreateTrackerList(self, request, context):
        name = tracker_lists.clean_name(request.name)

        if not request.user_id or not name or len(name) > tracker_lists.MAX_NAME_CHARS or request.kind not in tracker_lists.KINDS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"A list needs a name of 1 to {tracker_lists.MAX_NAME_CHARS} characters and a kind.",
            )

        space_id = await checked_space(request.space_id, context)

        try:
            made = await asyncio.to_thread(
                tracker_lists.create_list, request.user_id, name, request.kind, request.checklist, space_id,
            )
        except tracker_lists.SpaceNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Space not found.")
        except tracker_lists.KindsOff:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "These list types are switched off.")

        if made is None:
            held = await asyncio.to_thread(tracker_lists.all_lists, request.user_id)

            if len(held) >= tracker_lists.MAX_LISTS_PER_USER:
                await context.abort(
                    grpc.StatusCode.RESOURCE_EXHAUSTED,
                    f"You can keep at most {tracker_lists.MAX_LISTS_PER_USER} lists.",
                )

            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "You already have a list with that name.")

        return _list_item(request.user_id, made)

    async def RenameTrackerList(self, request, context):
        name = tracker_lists.clean_name(request.name)

        if not request.user_id or not request.id or not name or len(name) > tracker_lists.MAX_NAME_CHARS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, f"A list needs a name of 1 to {tracker_lists.MAX_NAME_CHARS} characters.",
            )

        if not await asyncio.to_thread(tracker_lists.get_list, request.user_id, request.id):
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        renamed = await asyncio.to_thread(tracker_lists.rename_list, request.user_id, request.id, name)

        if renamed is None:
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "You already have a list with that name.")

        return _list_item(request.user_id, renamed)

    async def DeleteTrackerList(self, request, context):
        if not request.user_id or not request.id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and id are required")

        found = await asyncio.to_thread(tracker_lists.get_list, request.user_id, request.id)

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        deleted = await asyncio.to_thread(tracker_lists.delete_list, request.user_id, request.id)

        return chat_pb2.DeleteRecordResponse(deleted=deleted)

    async def ClearTrackerList(self, request, context):
        if not request.user_id or not request.id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id and id are required")

        if not await asyncio.to_thread(tracker_lists.clear_list, request.user_id, request.id):
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        return chat_pb2.DeleteRecordResponse(deleted=True)

    async def CreateFact(self, request, context):
        content = _fact_text(request.content)

        if not request.user_id or not content:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"user_id and a fact of 1 to {facts_repo.MAX_FACT_CHARS} characters are required",
            )

        try:
            item = await facts.add_user_fact(request.user_id, content)
        except facts_repo.TooManyFacts:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"You can keep at most {facts_repo.MAX_FACTS_PER_USER} facts.",
            )
        except Exception:
            logger.exception("Could not add the fact")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not save the fact.")

        return chat_pb2.FactResponse(fact=to_fact(item))

    async def UpdateFact(self, request, context):
        content = _fact_text(request.content)

        if not request.user_id or not request.fact_id or not content:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"user_id, fact_id and a fact of 1 to {facts_repo.MAX_FACT_CHARS} characters are required",
            )

        try:
            item = await facts.edit_user_fact(request.user_id, request.fact_id, content)
        except facts_repo.FactNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Fact not found.")
        except Exception:
            logger.exception("Could not change the fact")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not save the fact.")

        return chat_pb2.FactResponse(fact=to_fact(item))

    async def DeleteFacts(self, request, context):
        if not request.user_id or (not request.all and not request.fact_ids):
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "user_id and fact_ids (or all) are required"
            )

        try:
            ids = await facts.delete_user_facts(
                request.user_id, None if request.all else list(request.fact_ids)
            )
        except Exception:
            logger.exception("Could not delete the facts")
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Could not delete the facts.")

        return chat_pb2.DeleteFactsResponse(fact_ids=ids)


def _fact_text(text: str) -> str:
    """The fact as it will be saved, or "" when it is empty or too long."""

    text = " ".join(strip_hidden_characters(text or "").split())

    return text if 0 < len(text) <= facts_repo.MAX_FACT_CHARS else ""


def _plain_number(value) -> str:
    """"450", "1250.5": a Decimal as plain text, without exponent or trailing zeros."""

    return format(value.normalize(), "f")


def _record_text(raw: str, limit: int) -> str | None:
    """A unit or category as it will be saved (trimmed, lower case, one space
    between words, no leading #), or None when it is too long."""

    text = " ".join(strip_hidden_characters(raw or "").strip().lstrip("#").lower().split())

    return text if len(text) <= limit else None


def _record_day(text: str) -> date | None:
    """The day, if it is a real one between 1970 and tomorrow (a day ahead of
    UTC is still "today" east of it); else None."""

    try:
        day = date.fromisoformat(text)
    except ValueError:
        return None

    latest = datetime.now(timezone.utc).date() + timedelta(days=1)

    return day if journal_repo.EARLIEST_DATE <= day <= latest else None


def _record_item(record: dict):
    return chat_pb2.RecordItem(
        id=record["id"], amount=_plain_number(record["amount"]), unit=record["unit"],
        category=record["category"], entry_date=record["date"].isoformat(), list_id=record.get("list_id") or "",
        done=bool(record.get("done")),
        **_detail_fields(record.get("detail") or {}),
    )


def _detail_fields(detail: dict) -> dict:
    return {
        "sets": detail.get("sets", 0), "reps": detail.get("reps", 0), "weight": detail.get("weight", ""),
        "weight_unit": detail.get("weight_unit", ""), "minutes": detail.get("minutes", 0),
    }


def _list_item(user_id: str, found: dict):
    return chat_pb2.TrackerListItem(
        user_id=user_id, id=found["id"], name=found["name"], kind=found["kind"],
        is_default=found["is_default"], count=found["count"], checklist=found["checklist"],
        space_id=found["space_id"],
    )


def to_proposal(item: dict):
    return chat_pb2.FactProposal(
        thread_id=item["thread_id"],
        conversation_id=item["conversation_id"],
        user_message_id=item["message_id"],
        assistant_message_id=answer_id_for(item["message_id"]),
        items=[
            chat_pb2.ProposedFact(
                index=int(entry.get("index", 0)),
                op=str(entry.get("op", "")),
                text=str(entry.get("text", "")),
                previous=str(entry.get("previous", "")),
                kind=str(entry.get("kind") or "fact"),
                title=str(entry.get("title", "")),
                date=str(entry.get("date", "")),
                date_unsure=bool(entry.get("date_unsure")),
                amount=str(entry.get("amount", "")),
                unit=str(entry.get("unit", "")),
                category=str(entry.get("category", "")),
                date_assumed=bool(entry.get("date_assumed")),
                list_id=str(entry.get("list_id", "")),
                list_name=str(entry.get("list_name", "")),
                sets=int(entry.get("sets") or 0),
                reps=int(entry.get("reps") or 0),
                weight=str(entry.get("weight") or ""),
                weight_unit=str(entry.get("weight_unit") or ""),
                minutes=int(entry.get("minutes") or 0),
                detail_text=str(entry.get("detail_text") or ""),
                time=str(entry.get("time") or ""),
                repeat=str(entry.get("repeat") or ""),
            )
            for entry in item["items"]
        ],
        created_at=to_timestamp(item["created_at"]),
    )


async def _budget_cards_after_save(user_id: str, result: dict) -> list:
    """The budget cards of the lists an approved card saved records into: kept
    with the answer to the question and returned. The records are already
    saved, so a failure here only loses the cards."""

    shown = []

    try:
        for list_id in result.get("recorded_lists") or []:
            card = await asyncio.to_thread(tracker_budget.snapshot, user_id, list_id)

            if card is None:
                continue

            if result.get("assistant_message_id"):
                await asyncio.to_thread(repository.add_card, result["assistant_message_id"], card)

            shown.append(to_budget_card(card))
    except Exception:
        logger.exception("Could not show the budget cards")

    return shown


def to_budget_card(card: dict):
    """A saved or fresh budget card (tracker_budget.snapshot) as a message."""

    return chat_pb2.BudgetCard(
        list_id=str(card.get("list_id", "")),
        list_name=str(card.get("list_name", "")),
        checklist=bool(card.get("checklist")),
        budget=str(card.get("budget", "")),
        unit=str(card.get("unit", "")),
        spent=str(card.get("spent", "")),
        planned=str(card.get("planned", "")),
        remaining=str(card.get("remaining", "")),
        over=bool(card.get("over")),
        skipped=int(card.get("skipped") or 0),
        missing=[str(unit) for unit in card.get("missing") or []],
        converted=[str(unit) for unit in card.get("converted") or []],
        items=[
            chat_pb2.BudgetItem(
                id=str(entry.get("id", "")),
                name=str(entry.get("name", "")),
                amount=str(entry.get("amount", "")),
                unit=str(entry.get("unit", "")),
                done=bool(entry.get("done")),
            )
            for entry in card.get("items") or []
            if isinstance(entry, dict)
        ],
        as_of=to_timestamp(card.get("as_of")),
        sentence=str(card.get("sentence", "")),
    )


def to_journal_entry(item: dict):
    return chat_pb2.JournalEntry(
        id=item["id"],
        title=item["title"],
        content=item.get("content", ""),
        preview=item.get("preview", ""),
        entry_date=item["entry_date"].isoformat(),
        mood=item.get("mood", 0),
        tags=item.get("tags", []),
        space_id=item.get("space_id", ""),
    )


def to_fact(item: dict):
    return chat_pb2.Fact(
        id=item["id"],
        content=item["content"],
        user_edited=item["user_edited"],
        created_at=to_timestamp(item["created_at"]),
        updated_at=to_timestamp(item["updated_at"]),
        conversation_id=item["conversation_id"],
        message_id=item["message_id"],
    )


# ---------- Start up ----------

async def serve():
    # Refuse to start without a service token (before doing anything else)
    token = require_service_token(SERVICE_TOKEN, ALLOW_NO_AUTH, BIND_HOST)

    # Stop right away if the encryption key is missing, not on the first message
    check_configured()

    # Create the database tables and the Qdrant collection if they are missing,
    # and add columns that older databases do not have yet
    prepare_schema()
    await asyncio.to_thread(create_collection)
    await asyncio.to_thread(create_facts_collection)

    # Load the embedding models now, so the first chat turn is not slow
    await asyncio.to_thread(warm_up)
    await asyncio.to_thread(rerank.warm_up)

    # The ticket interceptor hands each request's relay ticket to the records calls it makes
    server = grpc.aio.server(interceptors=[*server_interceptors(token), relay_hub.TicketInterceptor()])


    chat_pb2_grpc.add_ChatServiceServicer_to_server(ChatServicer(), server)
    chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
    # The orchestrator opens this stream; records calls go down it
    relay_pb2_grpc.add_RecordsRelayServicer_to_server(relay_hub.hub, server)

    add_port(server)
    await server.start()

    metrics.start(9101, "retriever")  # the dashboard at / and the numbers at /metrics (common/metrics.py)

    print(f"Chat service running on {BIND_HOST}:{PORT}")

    try:
        await server.wait_for_termination()
    except asyncio.CancelledError:
        await server.stop(grace=5)
        raise


if __name__ == "__main__":
    setup_logging("retriever")
    asyncio.run(serve())