"""chat_client: document_ids reach the chat service and excerpts keep their source."""

import importlib.util
from pathlib import Path

import pytest

import chat_pb2

# Load the real chat_client under a private name (other tests install a fake).
_spec = importlib.util.spec_from_file_location(
    "chat_client_docs_under_test",
    Path(__file__).resolve().parent.parent / "chat_client.py",
)
real = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real)

DOC = "11111111-1111-4111-8111-111111111111"


class FakeCall:
    def __init__(self, events):
        self._events = events
        self.cancelled = False

    def __aiter__(self):
        return self._iterate()

    async def _iterate(self):
        for event in self._events:
            yield event

    def cancel(self):
        self.cancelled = True


class FakeChatStub:
    def __init__(self, events):
        self.requests = []
        self._events = events

    def Chat(self, request, timeout=None, metadata=None):
        self.requests.append(request)
        return FakeCall(self._events)


def excerpt(**fields):
    base = dict(
        id="c1",
        similarity=0.8,
        role=chat_pb2.ROLE_UNSPECIFIED,
        content="Revenue was five.",
        document_id=DOC,
        filename="report.pdf",
        chunk_index=2,
        section_title="Results",
        page=3,
    )
    base.update(fields)
    return chat_pb2.RetrievedMessage(**base)


def past_message():
    return chat_pb2.RetrievedMessage(
        id="m1", similarity=0.7, role=chat_pb2.ROLE_USER, content="earlier"
    )


@pytest.fixture
def stub(monkeypatch):
    events = [
        chat_pb2.ChatEvent(context=chat_pb2.Context(messages=[past_message(), excerpt()])),
        chat_pb2.ChatEvent(token=chat_pb2.Token(text="Hi")),
        chat_pb2.ChatEvent(done=chat_pb2.Done(answer="Hi", user_message_id="u", assistant_message_id="a")),
    ]
    fake = FakeChatStub(events)
    monkeypatch.setattr(real, "_stubs", lambda: (fake, None))
    return fake


async def collect(**kwargs):
    return [item async for item in real.chat("alice-id", "chat-0001", "hello", **kwargs)]


@pytest.mark.asyncio
async def test_document_ids_are_sent_in_the_request(stub):
    await collect(document_ids=[DOC])

    assert list(stub.requests[0].document_ids) == [DOC]


@pytest.mark.asyncio
async def test_no_document_ids_by_default(stub):
    await collect()

    assert list(stub.requests[0].document_ids) == []


@pytest.mark.asyncio
async def test_an_excerpt_carries_its_source_in_the_payload(stub):
    events = await collect(document_ids=[DOC])
    _, results = events[0]
    payload = results[1]["payload"]

    assert payload["document_id"] == DOC
    assert payload["filename"] == "report.pdf"
    assert payload["chunk_index"] == 2
    assert payload["section_title"] == "Results"
    assert payload["page"] == 3
    assert payload["content"] == "Revenue was five."


@pytest.mark.asyncio
async def test_a_past_chat_message_keeps_exactly_its_old_shape(stub):
    events = await collect(document_ids=[DOC])
    _, results = events[0]

    assert set(results[0]["payload"]) == {"message_id", "role", "content", "timestamp"}


def test_empty_section_and_page_are_left_out_but_part_zero_stays():
    payload = real._result_for_frontend(excerpt(section_title="", page=0, chunk_index=0))["payload"]

    assert payload["chunk_index"] == 0
    assert "section_title" not in payload
    assert "page" not in payload


@pytest.mark.asyncio
async def test_a_web_source_keeps_its_address_and_the_query(stub):
    stub._events[0] = chat_pb2.ChatEvent(context=chat_pb2.Context(messages=[
        chat_pb2.RetrievedMessage(
            id="web-1", content="facts", filename="a.com", section_title="A page",
            url="https://a.com/1", source_kind="web", web_query="peru",
        ),
    ]))

    events = await collect(web_mode="auto")

    assert stub.requests[0].web_mode == "auto"
    payload = events[0][1][0]["payload"]
    assert (payload["url"], payload["filename"], payload["web_query"]) == ("https://a.com/1", "a.com", "peru")


@pytest.mark.asyncio
async def test_a_quiz_and_a_guide_come_back_in_the_pages_shape(monkeypatch):
    asked = []

    async def history_call(method, request, timeout):
        asked.append((method, request))

        if method == "StudyQuiz":
            return chat_pb2.StudyQuizResponse(questions=[chat_pb2.QuizQuestion(
                question="Q?", options=["a", "b", "c", "d"], correct=0, document_name="report.pdf",
            )])

        return chat_pb2.StudyGuideResponse(guide="A [C1].", sources=[excerpt()], document_names=["report.pdf"], partial=True)

    monkeypatch.setattr(real, "_history_call", history_call)

    quiz, guide = await real.study_quiz("u1", [DOC], 3), await real.study_guide("u1", [DOC])

    assert quiz == {"questions": [{
        "topic": "", "question": "Q?", "options": ["a", "b", "c", "d"], "correct": 0, "reason": "", "passage": "",
        "document_name": "report.pdf", "page": None, "answer": "", "points": [],
    }]}
    assert guide["sources"][0]["payload"]["filename"] == "report.pdf"
    assert (guide["guide"], guide["document_names"], guide["partial"]) == ("A [C1].", ["report.pdf"], True)
    assert [(m, r.user_id, list(r.document_ids)) for m, r in asked] == [("StudyQuiz", "u1", [DOC]), ("StudyGuide", "u1", [DOC])]


# ---------- spaces ----------

SPACE = "22222222-2222-4333-8444-555555555555"


@pytest.mark.asyncio
async def test_the_space_is_sent_with_the_question_the_list_and_a_move(stub, monkeypatch):
    class History:
        requests = []

        async def ListConversations(self, request, **_):
            self.requests.append(request)
            return chat_pb2.ListConversationsResponse(conversations=[chat_pb2.Conversation(id="c", space_id=SPACE)])

        async def MoveConversation(self, request, **_):
            self.requests.append(request)

    await collect(space_id=SPACE)
    await collect()
    assert [request.space_id for request in stub.requests] == [SPACE, ""]

    monkeypatch.setattr(real, "_stubs", lambda: (None, History()))
    listed = await real.list_conversations("alice-id", 20, None, SPACE)
    await real.move_conversation("alice-id", "chat-0001", SPACE)
    asked, moved = History.requests

    assert listed["items"][0]["space_id"] == SPACE
    assert (asked.user_id, asked.space_id) == ("alice-id", SPACE)
    assert (moved.user_id, moved.conversation_id, moved.space_id) == ("alice-id", "chat-0001", SPACE)
