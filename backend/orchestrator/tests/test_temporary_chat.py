"""Temporary chats on the connection: passed on as asked, never guessed, and closed with the page."""

import pytest

from conftest import service

CHAT = "conv-12345678"


def ask(ws, **more):
    ws.send_json({"query": "hello", "conversation_id": CHAT, **more})

    while True:
        message = ws.receive_json()
        if message.get("type") == "done" or "error" in message:
            return message


def closed():
    return [call for call in service.calls if call[0] == "forget_temporary"]


def test_it_is_passed_on_and_forgotten_when_the_page_is_left(logged_in, user):
    with logged_in.websocket_connect("/ws/chat") as ws:
        assert ask(ws, temporary=True)["answer"] == "Hello"
        assert service.chat_options[-1]["temporary"] is True and closed() == []

    assert closed() == [("forget_temporary", user.id, CHAT)]


def test_an_ordinary_chat_is_neither(logged_in):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ask(ws)

    assert "temporary" not in service.chat_options[-1] and closed() == []


@pytest.mark.parametrize("value", ["true", 1, None, []])
def test_an_unclear_setting_is_refused_instead_of_saving_the_chat(logged_in, value):
    with logged_in.websocket_connect("/ws/chat") as ws:
        assert ask(ws, temporary=value)["error"] == "Invalid temporary setting."

    assert service.chat_options == []


@pytest.mark.parametrize("code", [1006, 4001])
def test_a_lost_connection_keeps_it_for_the_page_that_is_still_open(logged_in, code):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ask(ws, temporary=True)
        ws.close(code)

    assert closed() == []
