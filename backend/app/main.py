"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import actors, health, rates, settlements
from app.config import Settings
from app.db import create_db_engine, create_session_factory
from app.errors import UnhandledErrorMiddleware, register_error_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else Settings.from_env()
    engine = create_db_engine(resolved.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(title="Settlement API", lifespan=lifespan)
    app.state.settings = resolved
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)

    # Order matters: the middleware added last is outermost. UnhandledErrorMiddleware
    # is added first so it runs inside CORSMiddleware and 500 responses get CORS headers.
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.cors_allowed_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Actor-Type", "X-Actor-Id"],
    )
    register_error_handlers(app)
    app.include_router(health.router, prefix="/api")
    app.include_router(actors.router, prefix="/api")
    app.include_router(settlements.router, prefix="/api")
    app.include_router(rates.router, prefix="/api")
    return app
