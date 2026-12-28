"""No table may be forgotten: every table of every service is in account_data.TABLES."""

import re
from pathlib import Path

import pytest

from account_data import TABLES

BACKEND = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("service", sorted(TABLES))
def test_every_table_of_the_service_is_listed(service):
    found = set(re.findall(r'__tablename__ = "(\w+)"', (BACKEND / service / "models.py").read_text(encoding="utf-8")))

    assert found and set(TABLES[service]) == found


def test_every_service_with_tables_is_listed():
    assert {path.parent.name for path in BACKEND.glob("*/models.py")} == set(TABLES)
