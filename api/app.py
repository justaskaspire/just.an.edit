"""FastAPI application factory and shared process lifecycle."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from aiogram import Bot
from fastapi import FastAPI

from api.routes.health import router as health_router
from bot.dispatcher import create_dispatcher
from core.config import Settings, get_settings
from core.runtime import Runtime


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the API and optionally run Telegram polling in the same process."""
    resolved_settings = settings or get_settings()
    runtime = Runtime.from_settings(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime.initialize()
        app.state.runtime = runtime
        polling_task: asyncio.Task[None] | None = None

        try:
            if resolved_settings.bot_token:
                # Fail closed: never run a bot without a configured owner ID.
                dispatcher = create_dispatcher(resolved_settings)
                bot = Bot(token=resolved_settings.bot_token)
                polling_task = asyncio.create_task(
                    dispatcher.start_polling(
                        bot,
                        handle_signals=False,
                        close_bot_session=True,
                    ),
                    name="telegram-polling",
                )
                # Let polling enter its startup path before serving requests.
                await asyncio.sleep(0)

            yield
        finally:
            if polling_task is not None:
                polling_task.cancel()
                with suppress(asyncio.CancelledError):
                    await polling_task
            runtime.close()
            app.state.runtime = None

    application = FastAPI(
        title="just.an.edit",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.include_router(health_router)
    return application


app = create_app()
