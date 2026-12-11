from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def test_database_url(tmp_path: Path) -> str:
    """Isolated SQLite file per test, never the development database."""
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def settings(test_database_url: str) -> Settings:
    return Settings(
        database_url=test_database_url,
        cors_allowed_origins=("http://localhost:5173",),
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # raise_server_exceptions=False lets us observe the real 500 response body.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
