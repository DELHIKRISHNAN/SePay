"""Test setup. Uses a separate PostgreSQL database that is wiped every test."""
import os

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")
if not TEST_URL or not (make_url(TEST_URL).database or "").endswith("_test"):
    pytest.exit("Set TEST_DATABASE_URL to a database whose name ends in _test.", 2)

# This must happen before anything from "app" is imported.
os.environ["DATABASE_URL"] = TEST_URL


def _create_test_database() -> None:
    url = make_url(TEST_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        found = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )
        if not found:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


_create_test_database()

from fastapi.testclient import TestClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import DEMO_USERS, seed  # noqa: E402
from app.services import llm  # noqa: E402
from tests.mock_llm import MockOllama  # noqa: E402

PASSWORDS = {username: password for username, password, _, _ in DEMO_USERS}


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def secure(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "secure")


@pytest.fixture
def vulnerable(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "vulnerable")


@pytest.fixture(params=["vulnerable", "secure"])
def both_modes(request, monkeypatch):
    monkeypatch.setattr(settings, "app_mode", request.param)
    return request.param


@pytest.fixture
def new_client():
    """Returns a function that makes a separate browser-like client."""
    return lambda: TestClient(app, follow_redirects=False)


@pytest.fixture
def login(new_client):
    """Returns a function that logs a demo user in and returns the client."""

    def _login(username: str) -> TestClient:
        client = new_client()
        response = client.post(
            "/login", data={"username": username, "password": PASSWORDS[username]}
        )
        assert response.status_code == 303, response.text
        return client

    return _login


@pytest.fixture
def ollama(monkeypatch):
    mock = MockOllama()
    monkeypatch.setattr(
        llm, "make_client", lambda: httpx.Client(transport=httpx.MockTransport(mock.handle))
    )
    return mock
