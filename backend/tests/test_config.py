from pathlib import Path

import pytest

from app.config import DEFAULT_DATABASE_URL, Settings

BACKEND_DIR = Path(__file__).resolve().parent.parent
SQLITE_PREFIX = "sqlite:///"


def _sqlite_path(url: str) -> Path:
    assert url.startswith(SQLITE_PREFIX)
    return Path(url.removeprefix(SQLITE_PREFIX))


def test_default_database_is_absolute_path_inside_backend_dir() -> None:
    path = _sqlite_path(DEFAULT_DATABASE_URL)

    assert path.is_absolute()
    assert path.parent.resolve() == BACKEND_DIR
    assert path.name == "settlement.db"


def test_default_database_does_not_depend_on_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)

    assert Settings.from_env().database_url == DEFAULT_DATABASE_URL


def test_database_url_env_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///override.db")

    assert Settings.from_env().database_url == "sqlite:///override.db"
