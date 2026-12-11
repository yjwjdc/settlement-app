"""Application settings loaded from environment variables."""

import os
from dataclasses import dataclass

# Development SQLite file, relative to the backend/ working directory (gitignored).
DEFAULT_DATABASE_URL = "sqlite:///./settlement.db"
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
