import pytest
from fastapi.testclient import TestClient

from app import db as database
from app.auth import throttle
from app.main import app


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite file, migrated like production."""
    monkeypatch.delenv("ALLOW_SIGNUP", raising=False)
    database.configure(f"sqlite:///{tmp_path / 'test.db'}")
    throttle.reset()
    yield
    database.engine.dispose()


@pytest.fixture
def client():
    # https so the Secure session cookie is sent back, as in production
    with TestClient(app, base_url="https://testserver") as c:
        yield c
