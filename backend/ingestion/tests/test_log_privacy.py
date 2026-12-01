"""F-08: file names are user text and never reach the log."""

import logging

from test_service import api, store  # noqa: F401  (fixtures)

NAME = "alice-salary-review.txt"


def test_uploads_log_no_file_name(api, caplog):  # noqa: F811
    with caplog.at_level(logging.DEBUG):
        api.upload(name=NAME)
        api.upload(name=NAME)                      # a duplicate
        api.upload(name=NAME, content=b"")         # empty
        api.upload(name="alice-salary.exe")        # wrong type
        api.upload(name="alice-salary.pdf", content=b"not a pdf")

    assert caplog.records  # something was logged
    assert "alice" not in caplog.text and "salary" not in caplog.text
