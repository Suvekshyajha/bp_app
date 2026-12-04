"""What a user searches for never reaches the server's access log."""

import logging

import main  # noqa: F401  (adds the filter)


def test_the_query_is_left_out_of_the_access_log():
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/journal?q=secret+words", "1.1", 200), None,
    )

    for check in logging.getLogger("uvicorn.access").filters:
        check.filter(record)

    assert "secret" not in record.getMessage()
    assert "/api/journal " in record.getMessage()
