import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

TEST_DATABASE_URL = os.environ.get("EIFOUNDER_TEST_DATABASE_URL")
if not TEST_DATABASE_URL or not TEST_DATABASE_URL.startswith("postgresql+psycopg://"):
    raise pytest.UsageError("Set EIFOUNDER_TEST_DATABASE_URL to a migrated PostgreSQL database.")

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["COOKIE_SECURE"] = "true"

from eifounder.main import app  # noqa: E402

HEADERS = {"X-EiFounder-Request": "1"}
PASSWORD = "a long valid password 412"


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", headers=HEADERS) as browser:
        yield browser


@pytest.fixture
def register():
    def create(client, *, locale="pt-BR"):
        email = f"{uuid4().hex}@example.com"
        response = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": PASSWORD, "locale": locale},
        )
        assert response.status_code == 201, response.json()
        return email, response

    return create
