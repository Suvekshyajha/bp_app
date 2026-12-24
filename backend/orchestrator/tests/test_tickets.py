import pytest

import tickets


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(tickets, "_now", lambda: now[0])
    tickets.reset()

    class Clock:
        def advance(self, seconds):
            now[0] += seconds

    yield Clock()
    tickets.reset()


def test_an_issued_ticket_names_its_user():
    ticket = tickets.issue("user-a")

    assert tickets.lookup(ticket) == "user-a"
    assert len(ticket) >= 40 and tickets.issue("user-a") != ticket


def test_unknown_empty_and_guessed_tickets_name_nobody():
    tickets.issue("user-a")

    assert tickets.lookup("nope") is None
    assert tickets.lookup("") is None
    assert tickets.lookup(None) is None


def test_a_ticket_is_never_another_users(clock):
    a, b = tickets.issue("user-a"), tickets.issue("user-b")

    assert (tickets.lookup(a), tickets.lookup(b)) == ("user-a", "user-b")


def test_a_closed_ticket_works_for_the_grace_then_stops(clock):
    ticket = tickets.issue("user-a")
    tickets.close(ticket)

    clock.advance(tickets.GRACE_SECONDS - 1)
    assert tickets.lookup(ticket) == "user-a"

    clock.advance(2)
    assert tickets.lookup(ticket) is None


def test_closing_twice_does_not_extend_the_grace(clock):
    ticket = tickets.issue("user-a")
    tickets.close(ticket)
    clock.advance(tickets.GRACE_SECONDS - 5)
    tickets.close(ticket)
    clock.advance(10)

    assert tickets.lookup(ticket) is None


def test_an_open_ticket_expires_at_its_lifetime(clock):
    ticket = tickets.issue("user-a")

    clock.advance(tickets.MAX_LIFETIME_SECONDS - 1)
    assert tickets.lookup(ticket) == "user-a"

    clock.advance(2)
    assert tickets.lookup(ticket) is None


def test_the_grace_never_extends_an_expired_ticket(clock):
    ticket = tickets.issue("user-a")
    clock.advance(tickets.MAX_LIFETIME_SECONDS - 10)
    tickets.close(ticket)

    clock.advance(20)  # still inside the grace, but past the lifetime
    assert tickets.lookup(ticket) is None


def test_at_the_cap_the_oldest_of_that_user_goes_and_others_are_untouched(monkeypatch):
    monkeypatch.setattr(tickets, "MAX_PER_USER", 3)
    other = tickets.issue("user-b")
    first = tickets.issue("user-a")
    rest = [tickets.issue("user-a") for _ in range(3)]

    assert tickets.lookup(first) is None
    assert all(tickets.lookup(t) == "user-a" for t in rest)
    assert tickets.lookup(other) == "user-b"


def test_close_of_nothing_is_harmless():
    tickets.close(None)
    tickets.close("unknown")
