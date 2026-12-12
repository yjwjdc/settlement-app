from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.config import DEFAULT_DATABASE_URL, Settings
from app.db import get_session

BACKEND_DIR = Path(__file__).resolve().parent.parent
SPEC_TABLES = {
    "managers",
    "dealer_grades",
    "dealers",
    "pharma_companies",
    "products",
    "special_rates",
    "events",
    "prescriptions",
    "settlements",
    "settlement_dealer_results",
    "settlement_line_results",
}


def test_test_database_is_separate_from_dev_database(settings: Settings) -> None:
    assert settings.database_url != DEFAULT_DATABASE_URL
    assert "test.db" in settings.database_url


def test_request_scoped_session_uses_test_database(
    app: FastAPI, client: TestClient, tmp_path: Path
) -> None:
    @app.get("/api/_test/db")
    def _db(session: Session = Depends(get_session)) -> dict[str, int]:  # noqa: B008
        return {"value": session.execute(text("SELECT 1")).scalar_one()}

    response = client.get("/api/_test/db")

    assert response.status_code == 200
    assert response.json() == {"value": 1}
    assert (tmp_path / "test.db").exists()


def test_alembic_upgrade_head_succeeds_on_empty_database(tmp_path: Path) -> None:
    db_path = tmp_path / "alembic.db"
    url = f"sqlite:///{db_path.as_posix()}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)

    command.upgrade(config, "head")

    engine = create_engine(url)
    try:
        # Issue #3: head creates exactly the spec section 7 tables (+ Alembic bookkeeping).
        tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert tables == SPEC_TABLES
    finally:
        engine.dispose()
