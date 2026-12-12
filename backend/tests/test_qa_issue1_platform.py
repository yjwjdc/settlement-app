"""QA tests for Issue #1: health, CORS, settings, test DB isolation and Alembic."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.config import DEFAULT_DATABASE_URL, Settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_DB = BACKEND_DIR / "settlement.db"
ALLOWED_ORIGIN = "http://localhost:5173"
DISALLOWED_ORIGIN = "http://evil.example.com"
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


def _db_state(path: Path) -> tuple[bool, int, int]:
    if not path.exists():
        return (False, 0, 0)
    stat = path.stat()
    return (True, stat.st_size, stat.st_mtime_ns)


# --- health ---------------------------------------------------------------------


def test_health_with_arbitrary_actor_headers_still_ok(client: TestClient) -> None:
    response = client.get(
        "/api/health", headers={"X-Actor-Type": "garbage", "X-Actor-Id": "not-a-number"}
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["content-type"].startswith("application/json")


def test_health_trailing_slash_is_framework_default_redirect(client: TestClient) -> None:
    # Documented behavior: FastAPI's redirect_slashes redirects /api/health/ -> /api/health.
    response = client.get("/api/health/", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"].endswith("/api/health")


# --- CORS -----------------------------------------------------------------------


def test_cors_simple_request_allowed_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": ALLOWED_ORIGIN})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_cors_preflight_allows_get_and_post(client: TestClient, method: str) -> None:
    response = client.options(
        "/api/health",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "Content-Type, X-Actor-Type, X-Actor-Id",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    methods = {m.strip() for m in response.headers["access-control-allow-methods"].split(",")}
    assert method in methods


def test_cors_preflight_rejects_disallowed_origin(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={"Origin": DISALLOWED_ORIGIN, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_cors_preflight_rejects_unlisted_method(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": "DELETE"},
    )

    assert response.status_code == 400


def test_cors_preflight_rejects_unlisted_header(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Evil-Header",
        },
    )

    assert response.status_code == 400


def test_cors_no_wildcard_and_no_credentials(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": ALLOWED_ORIGIN})

    assert response.headers["access-control-allow-origin"] != "*"
    assert "access-control-allow-credentials" not in response.headers


def test_cors_similar_origins_are_rejected(client: TestClient) -> None:
    for origin in (
        "http://localhost:5174",
        "https://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5173.evil.example.com",
    ):
        response = client.get("/api/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in response.headers, origin


# --- settings -------------------------------------------------------------------


def test_default_cors_origin_is_only_dev_frontend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)

    assert Settings.from_env().cors_allowed_origins == (ALLOWED_ORIGIN,)


def test_cors_origins_env_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", " http://a.example , ,http://b.example ")

    assert Settings.from_env().cors_allowed_origins == ("http://a.example", "http://b.example")


def test_cors_origins_env_empty_means_none_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "")
    settings = Settings.from_env()

    assert settings.cors_allowed_origins == ()


# --- test DB isolation ------------------------------------------------------------


def test_client_fixture_ignores_database_url_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, settings: Settings
) -> None:
    leaked = tmp_path / "leaked-from-env.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{leaked.as_posix()}")

    app = create_app(settings)
    with TestClient(app) as test_client:
        assert test_client.get("/api/health").status_code == 200

    assert app.state.settings.database_url == settings.database_url
    assert settings.database_url != DEFAULT_DATABASE_URL
    assert str(app.state.engine.url) != DEFAULT_DATABASE_URL
    assert not leaked.exists()


def test_running_test_suite_does_not_touch_dev_database(tmp_path: Path) -> None:
    """Behavioral check: run the other test modules in a subprocess and verify the
    development DB file (backend/settlement.db) is neither created nor modified."""
    before = _db_state(DEV_DB)
    test_files = sorted(
        str(p) for p in (BACKEND_DIR / "tests").glob("test_*.py") if p.name != Path(__file__).name
    )
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}

    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            f"--basetemp={tmp_path / 'inner'}",
            *test_files,
        ],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stdout[-2000:]
    assert _db_state(DEV_DB) == before


# --- Alembic ----------------------------------------------------------------------


def _alembic_config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def test_alembic_upgrade_head_is_idempotent_on_empty_db(tmp_path: Path) -> None:
    before = _db_state(DEV_DB)
    url = f"sqlite:///{(tmp_path / 'qa-alembic.db').as_posix()}"
    config = _alembic_config(url)

    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = create_engine(url)
    try:
        # Issue #3 added the spec section 7 tables; a second upgrade must not change them.
        assert set(inspect(engine).get_table_names()) - {"alembic_version"} == SPEC_TABLES
    finally:
        engine.dispose()
    assert _db_state(DEV_DB) == before


def test_alembic_cli_upgrade_head_uses_database_url_env(tmp_path: Path) -> None:
    """`alembic upgrade head` via CLI with DATABASE_URL set must use that DB, not the dev DB."""
    before = _db_state(DEV_DB)
    target = tmp_path / "cli.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite:///{target.as_posix()}"

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert target.exists()
    assert _db_state(DEV_DB) == before


def test_alembic_runs_from_other_cwd_with_explicit_config(tmp_path: Path) -> None:
    before = _db_state(DEV_DB)
    target = tmp_path / "othercwd.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite:///{target.as_posix()}"

    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(BACKEND_DIR / "alembic.ini"),
            "upgrade",
            "head",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert target.exists()
    assert _db_state(DEV_DB) == before
