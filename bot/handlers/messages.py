"""Initial owner-only Telegram conversation handlers."""

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from bot.security import is_owner


def create_message_router(owner_telegram_id: int) -> Router:
    router = Router(name="owner_messages")

    async def allowed(message: Message) -> bool:
        user_id = message.from_user.id if message.from_user else None
        if is_owner(user_id, owner_telegram_id):
            return True
        await message.answer("Sorry, this bot is private.")
        return False

    @router.message(CommandStart())
    async def start(message: Message) -> None:
        if not await allowed(message):
            return
        await message.answer(
            "Welcome to just.an.edit!\n\n"
            "Send me editing instructions or upload media. "
            "Use /help to see the current commands."
        )

    @router.message(Command("help"))
    async def help_command(message: Message) -> None:
        if not await allowed(message):
            return
        await message.answer(
            "just.an.edit — private video editing assistant\n\n"
            "/start — start the bot\n"
            "/help — show commands\n"
            "/status — check the integration status\n\n"
            "You can also send a video, photo, audio file, or editing instruction."
        )

    @router.message(Command("status"))
    async def status(message: Message) -> None:
        if not await allowed(message):
            return
        await message.answer(
            "Telegram integration: connected\n"
            "Project storage and editing engine: not implemented yet."
        )

    @router.message(
        F.photo | F.video | F.audio | F.document | F.animation |
        F.voice | F.video_note
    )
    async def media_intake(message: Message) -> None:
        if not await allowed(message):
            return

        media = (
            message.video or message.audio or message.document or
            message.animation or message.voice or message.video_note
        )
        if message.photo:
            await message.answer(
                "Photo received. Media downloading and project storage "
                "will be added in Phase 3. This photo has not been saved."
            )
            return

        name = getattr(media, "file_name", None) or "not provided"
        size = getattr(media, "file_size", None)
        size_text = f"{size} bytes" if size is not None else "unknown"
        await message.answer(
            f"Media received: {name}\n"
            f"Size: {size_text}\n\n"
            "This is an intake check only. The file has not been downloaded "
            "or saved; project storage is coming in Phase 3."
        )

    @router.message(F.text)
    async def text_instruction(message: Message) -> None:
        if not await allowed(message):
            return
        await message.answer(
            "Editing instruction received. The project manager and AI editing "
            "planner are not connected yet, so this message has not been saved "
            "or turned into an edit."
        )

    return router
