import os
import tempfile

# Base de test isolée : doit être posé avant tout import de jos.
os.environ.setdefault("JOS_HOME", tempfile.mkdtemp(prefix="jos-test-"))
os.environ["JOS_SCHEDULER"] = "0"

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def client():
    from jos.app import app
    with TestClient(app) as c:
        yield c
