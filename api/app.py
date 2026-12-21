"""FastAPI application factory and shared process lifecycle."""

import asyncio
import logging
from pathlib import Path
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from aiogram import Bot
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api.routes.health import router as health_router
from api.routes.miniapp import router as miniapp_router
from bot.dispatcher import create_dispatcher
from core.config import Settings, get_settings
from core.runtime import Runtime

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the API and optionally run Telegram polling in the same process."""
    resolved_settings = settings or get_settings()
    runtime = Runtime.from_settings(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime.initialize()
        app.state.runtime = runtime
        app.state.telegram_status = "disabled"
        polling_task: asyncio.Task[None] | None = None

        try:
            if resolved_settings.bot_token:
                # Fail closed: never run a bot without a configured owner ID.
                dispatcher = create_dispatcher(resolved_settings, runtime)
                bot = Bot(token=resolved_settings.bot_token)
                app.state.telegram_status = "starting"

                async def run_polling() -> None:
                    app.state.telegram_status = "running"
                    await dispatcher.start_polling(
                        bot,
                        handle_signals=False,
                        close_bot_session=True,
                    )

                polling_task = asyncio.create_task(
                    run_polling(),
                    name="telegram-polling",
                )

                def observe_polling(task: asyncio.Task[None]) -> None:
                    if task.cancelled():
                        app.state.telegram_status = "stopped"
                        return
                    error = task.exception()
                    if error is not None:
                        app.state.telegram_status = (
                            f"error:{type(error).__name__}"
                        )
                        logger.error(
                            "Telegram polling task stopped unexpectedly",
                            exc_info=(type(error), error, error.__traceback__),
                        )
                    else:
                        app.state.telegram_status = "stopped"

                polling_task.add_done_callback(observe_polling)
                # Allow the polling coroutine to enter its startup path.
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
    application.include_router(miniapp_router)
    miniapp_dist = Path(__file__).resolve().parents[1] / "miniapp" / "dist"
    if miniapp_dist.is_dir():
        application.mount("/", StaticFiles(directory=miniapp_dist, html=True), name="miniapp")
    return application


app = create_app()
