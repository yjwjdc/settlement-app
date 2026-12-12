from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.clock import FixedClock, get_clock
from app.config import Settings
from app.db import create_db_engine, create_session_factory
from app.domain.months import KST
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Default "now" of every API test: before 2026-11 becomes confirmable (2026-12-15 KST),
# so results never depend on the real date. Tests move it with ``clock.set(...)``.
DEFAULT_TEST_NOW = datetime(2026, 12, 12, 12, 0, tzinfo=KST)


@pytest.fixture
def test_database_url(tmp_path: Path) -> str:
    """Isolated SQLite file per test, never the development database."""
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def migrated_engine(test_database_url: str) -> Iterator[Engine]:
    """Engine (FK enforcement on) for an isolated test DB upgraded to Alembic head."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", test_database_url)
    command.upgrade(config, "head")
    engine = create_db_engine(test_database_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db_session(migrated_engine: Engine) -> Iterator[Session]:
    session = create_session_factory(migrated_engine)()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def settings(test_database_url: str) -> Settings:
    return Settings(
        database_url=test_database_url,
        cors_allowed_origins=("http://localhost:5173",),
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(DEFAULT_TEST_NOW)


@pytest.fixture
def app(settings: Settings, clock: FixedClock) -> FastAPI:
    application = create_app(settings)
    application.dependency_overrides[get_clock] = lambda: clock
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # raise_server_exceptions=False lets us observe the real 500 response body.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
