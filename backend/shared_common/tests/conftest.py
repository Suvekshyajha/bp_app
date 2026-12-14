import os

from cryptography.fernet import Fernet

os.environ["CHAT_ENCRYPTION_KEYS"] = Fernet.generate_key().decode()

import pytest


@pytest.fixture(autouse=True)
def fresh_resilience():
    """No test sees another test's call counts, open breaker or cached query vectors."""

    from common import resilience

    resilience.reset()
    yield
    resilience.reset()
