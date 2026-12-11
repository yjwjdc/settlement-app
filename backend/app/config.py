"""Application settings loaded from environment variables."""

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
# Development SQLite file at backend/settlement.db (gitignored), independent of the cwd.
DEFAULT_DATABASE_URL = f"sqlite:///{(BACKEND_DIR / 'settlement.db').as_posix()}"
# Only the Vite development server is allowed by default.
DEFAULT_CORS_ALLOWED_ORIGINS: tuple[str, ...] = ("http://localhost:5173",)


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    cors_allowed_origins: tuple[str, ...] = DEFAULT_CORS_ALLOWED_ORIGINS

    @classmethod
    def from_env(cls) -> "Settings":
        """Read `DATABASE_URL` and `CORS_ALLOWED_ORIGINS` (comma separated)."""
        raw_origins = os.environ.get("CORS_ALLOWED_ORIGINS")
        origins = (
            tuple(origin.strip() for origin in raw_origins.split(",") if origin.strip())
            if raw_origins is not None
            else DEFAULT_CORS_ALLOWED_ORIGINS
        )
        return cls(
            database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
            cors_allowed_origins=origins,
        )
