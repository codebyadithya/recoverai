import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def settings() -> Settings:
    # Isolated temp SQLite file per test; never touches the local dev database.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        yield Settings(
            _env_file=None,
            database_url=f"sqlite:///{(Path(tmp) / 'test.db').as_posix()}",
            app_env="test",
        )


@pytest.fixture()
def client(settings):
    app = create_app(settings)
    with TestClient(app) as c:  # context manager runs the lifespan
        yield c


@pytest.fixture()
def db(client):
    session = client.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def seeded(client):
    r = client.post("/api/invoices/seed")
    assert r.status_code == 200
    return client
