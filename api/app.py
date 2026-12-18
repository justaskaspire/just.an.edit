"""FastAPI application factory and lifecycle management."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from api.routes.health import router as health_router
from core.config import Settings, get_settings
from core.runtime import Runtime


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the API and initialize shared resources during startup."""
    resolved_settings = settings or get_settings()
    runtime = Runtime.from_settings(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime.initialize()
        app.state.runtime = runtime
        try:
            yield
        finally:
            # Database connections are short-lived; there is no persistent
            # connection or worker to close at this stage.
            app.state.runtime = None

    application = FastAPI(
        title="just.an.edit",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.include_router(health_router)
    return application


app = create_app()
