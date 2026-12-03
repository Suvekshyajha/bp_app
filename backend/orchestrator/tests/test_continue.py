"""POST /conversations/{id}/continue: the login, the user, and the answers."""

import grpc
import pytest

from conftest import ChatServiceError


def test_continue_requires_login(client):
    assert client.post("/api/conversations/chat-0001/continue").status_code == 401


def test_continue_returns_the_new_chat_for_the_logged_in_user(logged_in, user, fake_service):
    fake_service.continued = {"conversation_id": "new-1", "title": "abc (2)"}

    response = logged_in.post("/api/conversations/chat-0001/continue")

    assert response.status_code == 200
    assert response.json() == {"conversation_id": "new-1", "title": "abc (2)"}
    assert ("continue_conversation", user.id, "chat-0001") in fake_service.calls


def test_continue_of_another_users_chat_is_404(logged_in, fake_service):
    fake_service.history_error = ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")

    assert logged_in.post("/api/conversations/chat-0001/continue").status_code == 404


def test_continue_is_503_when_the_summary_could_not_be_made(logged_in, fake_service):
    fake_service.history_error = ChatServiceError(grpc.StatusCode.UNAVAILABLE, "x")

    assert logged_in.post("/api/conversations/chat-0001/continue").status_code == 503


def test_continue_with_a_malformed_id_is_404_without_calling_the_service(logged_in, fake_service):
    assert logged_in.post("/api/conversations/bad id!/continue").status_code == 404
    assert not any(call[0] == "continue_conversation" for call in fake_service.calls)


def test_the_list_and_the_messages_carry_the_links(logged_in, fake_service):
    fake_service.conversations = {
        "items": [{"id": "c1", "title": "t", "continued_from": None, "continued_to": "c2"}],
        "next_cursor": None,
    }
    fake_service.messages = {"items": [], "next_cursor": None, "continued_from": "c0", "continued_to": None}

    assert logged_in.get("/api/conversations").json()["items"][0]["continued_to"] == "c2"
    assert logged_in.get("/api/conversations/chat-0001/messages").json()["continued_from"] == "c0"
