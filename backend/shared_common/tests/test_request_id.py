"""The request id comes from outside (a header) and is written on every log line and sent to every service."""

import pytest

from common import log


@pytest.mark.parametrize("given", ["3f2a9c01b7de", "3f2a9c01-b7de-4a11-9c55-aa01b7de3f2a", "trace_1.2", "-"])
def test_an_ordinary_id_is_kept(given):
    assert log.set_request_id(given) == given
    assert log.get_request_id() == given


@pytest.mark.parametrize("given", [
    "a" * 65, "two words", "id\nERROR fake line", "id\n", "café", "\x00", "[records] fake", "a;b", " ",
])
def test_anything_else_is_replaced_by_a_new_id(given):
    found = log.set_request_id(given)

    assert found != given
    assert len(found) == 12 and found.isalnum()
    assert log.get_request_id() == found
