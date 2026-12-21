"""Owner-only Telegram handlers for project management and media intake."""

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import FSInputFile, Message

from bot.security import is_owner
from core.models import MediaKind, ProjectStatus
from core.runtime import Runtime


def create_message_router(owner_telegram_id: int, runtime: Runtime) -> Router:
    router = Router(name="owner_messages")

    async def allowed(message: Message) -> bool:
        user_id = message.from_user.id if message.from_user else None
        if is_owner(user_id, owner_telegram_id):
            return True
        await message.answer("Sorry, this bot is private.")
        return False

    def current_project():
        project_id = runtime.active_project_id
        project = runtime.project_manager.get_project(project_id) if project_id else None
        if project is None or project.status != ProjectStatus.ACTIVE:
            projects = runtime.project_manager.list_projects(include_archived=False)
            project = projects[0] if projects else None
            runtime.active_project_id = project.id if project else None
        return project

    @router.message(CommandStart())
    async def start(message: Message) -> None:
        if not await allowed(message):
            return
        project = current_project()
        active_line = f"Active project: {project.title}" if project else "No project selected. Use /new <title>."
        await message.answer(
            "Welcome to just.an.edit!\n\n"
            f"{active_line}\n"
            "Use /help to see project commands. Upload media after selecting a project."
        )

    @router.message(Command("help"))
    async def help_command(message: Message) -> None:
        if not await allowed(message):
            return
        await message.answer(
            "just.an.edit — private project workspace\n\n"
            "/new <title> — create a project\n"
            "/projects — list projects\n"
            "/open <project_id> — select a project\n"
            "/duplicate [project_id] — duplicate a project and its media\n"
            "/archive [project_id] — archive a project\n"
            "/folder <name> — create a folder\n"
            "/folders — list folders\n"
            "/move <folder_id|none> — organize the active project\n"
            "/media — list active project media\n"
            "/revisions — list saved timeline revisions\n"
            "/restore <number> — restore a saved timeline revision\n"
            "/render — render all videos in the active project\n"
            "/ffmpeg — check FFmpeg availability\n"
            "/status — check project storage status\n"
            "/help — show commands\n\n"
            "Send a video, photo, or audio file to add it to the active project."
        )

    @router.message(Command("new"))
    async def new_project(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        title = (command.args or "").strip() or "Untitled project"
        try:
            project = runtime.project_manager.create_project(title)
        except Exception as exc:
            await message.answer(f"Could not create project: {exc}")
            return
        runtime.active_project_id = project.id
        await message.answer(
            f"Project created and selected: {project.title}\nID: {project.id}"
        )

    @router.message(Command("projects"))
    async def projects(message: Message) -> None:
        if not await allowed(message):
            return
        items = runtime.project_manager.list_projects()
        if not items:
            await message.answer("No projects yet. Create one with /new <title>.")
            return
        lines = ["Your projects:"]
        for project in items[:30]:
            marker = " ▶" if project.id == runtime.active_project_id else ""
            state = "archived" if project.status == ProjectStatus.ARCHIVED else "active"
            lines.append(f"• {project.title} [{state}]{marker}\n  {project.id}")
        await message.answer("\n".join(lines))

    @router.message(Command("open"))
    async def open_project(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        try:
            project_id = UUID((command.args or "").strip())
        except ValueError:
            await message.answer("Usage: /open <project_id>")
            return
        project = runtime.project_manager.get_project(project_id)
        if project is None or project.status != ProjectStatus.ACTIVE:
            await message.answer("Active project not found.")
            return
        runtime.active_project_id = project.id
        await message.answer(f"Selected: {project.title}")

    @router.message(Command("duplicate"))
    async def duplicate_project(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        args = (command.args or "").strip()
        try:
            source_id = UUID(args) if args else (
                current_project().id if current_project() else None
            )
            if source_id is None:
                raise ValueError
            duplicate = runtime.media_library.duplicate_project(source_id)
        except ValueError as exc:
            await message.answer(f"Could not duplicate project: {exc}")
            return
        except Exception:
            await message.answer("Project duplication failed. The original project was not changed.")
            return
        runtime.active_project_id = duplicate.id
        await message.answer(
            f"Project duplicated and selected: {duplicate.title}\nID: {duplicate.id}"
        )

    @router.message(Command("archive"))
    async def archive_project(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        args = (command.args or "").strip()
        try:
            project_id = UUID(args) if args else (
                current_project().id if current_project() else None
            )
        except ValueError:
            await message.answer("Usage: /archive [project_id]")
            return
        if project_id is None:
            await message.answer("There is no active project to archive.")
            return
        archived = runtime.project_manager.archive_project(project_id)
        if archived is None:
            await message.answer("Project not found.")
            return
        if runtime.active_project_id == archived.id:
            runtime.active_project_id = None
            current_project()
        await message.answer(f"Archived: {archived.title}")

    @router.message(Command("folder"))
    async def create_folder(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        name = (command.args or "").strip()
        try:
            folder = runtime.project_manager.create_folder(name)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await message.answer(f"Folder created: {folder.name}\nID: {folder.id}")

    @router.message(Command("folders"))
    async def list_folders(message: Message) -> None:
        if not await allowed(message):
            return
        folders = runtime.project_manager.list_folders()
        if not folders:
            await message.answer("No folders yet. Create one with /folder <name>.")
            return
        await message.answer(
            "Project folders:\n" + "\n".join(
                f"• {folder.name}\n  {folder.id}" for folder in folders
            )
        )

    @router.message(Command("move"))
    async def move_project(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create or select a project first.")
            return
        raw = (command.args or "").strip()
        if not raw:
            await message.answer("Usage: /move <folder_id|none>")
            return
        try:
            folder_id = None if raw.lower() == "none" else UUID(raw)
            moved = runtime.project_manager.move_project(project.id, folder_id)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await message.answer(
            f"Moved {moved.title} to "
            + ("Unfiled" if moved.folder_id is None else f"folder {moved.folder_id}")
        )

    @router.message(Command("media"))
    async def list_media(message: Message) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create a project first with /new <title>.")
            return
        assets = runtime.media_library.list_media(project.id)
        if not assets:
            await message.answer(f"No media saved in {project.title} yet.")
            return
        lines = [f"Media in {project.title}:"]
        for asset in assets[:40]:
            lines.append(
                f"• {asset.original_filename} — {asset.kind}, {asset.size_bytes} bytes"
            )
        await message.answer("\n".join(lines))

    @router.message(Command("revisions"))
    async def list_revisions(message: Message) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create a project first.")
            return
        revisions = runtime.database.list_revisions(project.id)
        if not revisions:
            await message.answer("No saved revisions yet.")
            return
        await message.answer(
            f"Saved revisions for {project.title}:\n" + "\n".join(
                f"• #{revision.revision_number} — {revision.note or 'Saved'} "
                f"({revision.created_at.isoformat()})"
                for revision in revisions[-30:]
            )
        )

    @router.message(Command("restore"))
    async def restore_revision(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create or select a project first.")
            return
        try:
            revision_number = int((command.args or "").strip())
            if revision_number < 1:
                raise ValueError
            timeline = runtime.project_manager.restore_revision(
                project.id, revision_number
            )
        except ValueError as exc:
            await message.answer(f"Could not restore revision. Usage: /restore <number>. {exc}")
            return
        await message.answer(
            f"Restored revision #{revision_number} as a new saved revision. "
            f"Timeline frame rate: {timeline.frame_rate} fps."
        )

    @router.message(Command("ffmpeg"))
    async def ffmpeg_status(message: Message) -> None:
        if not await allowed(message):
            return
        diagnostics = await asyncio.to_thread(
            runtime.render_service.ffmpeg.diagnostics
        )
        lines = [
            "FFmpeg environment check",
            "FFmpeg: " + ("FOUND" if diagnostics["ffmpeg_found"] else "MISSING"),
            "FFprobe: " + ("FOUND" if diagnostics["ffprobe_found"] else "MISSING"),
            "libx264 encoder: " + ("FOUND" if diagnostics["libx264_found"] else "MISSING"),
        ]
        if diagnostics.get("ffmpeg_version"):
            lines.append(str(diagnostics["ffmpeg_version"]))
        if diagnostics.get("ffprobe_version"):
            lines.append(str(diagnostics["ffprobe_version"]))
        lines.append(
            "Render engine: READY" if diagnostics["ready"]
            else "Render engine: NOT READY — required host components are missing."
        )
        await message.answer("\n".join(lines))

    @router.message(Command("render"))
    async def render_project(message: Message) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create or select a project first.")
            return
        assets = runtime.media_library.list_media(project.id)
        await message.answer("Render queued. Preparing and checking your video clips…")
        try:
            job, output = await asyncio.to_thread(
                runtime.render_service.render_project, project, assets
            )
        except Exception as exc:
            await message.answer(f"Render failed: {type(exc).__name__}: {exc}")
            return
        size_mb = output.stat().st_size / (1024 * 1024)
        try:
            await message.answer_video(
                FSInputFile(output),
                caption=f"Render complete — {project.title}\nSize: {size_mb:.1f} MiB",
                supports_streaming=True,
            )
        except Exception as exc:
            await message.answer(
                "The render completed and is saved on the host, but Telegram could not "
                f"deliver it ({type(exc).__name__}). Output size: {size_mb:.1f} MiB."
            )

    @router.message(Command("status"))
    async def status(message: Message) -> None:
        if not await allowed(message):
            return
        project = current_project()
        lines = [
            "Telegram integration: connected",
            f"Project storage: ready ({runtime.media_storage.max_bytes} bytes per file limit)",
            f"Projects: {len(runtime.project_manager.list_projects())}",
            f"Active project: {project.title if project else 'none'}",
        ]
        await message.answer("\n".join(lines))

    @router.message(
        F.photo | F.video | F.audio | F.document | F.animation |
        F.voice | F.video_note
    )
    async def media_intake(message: Message) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create a project first with /new <title>, then upload again.")
            return

        media = (
            message.photo[-1] if message.photo else
            message.video or message.audio or message.document or
            message.animation or message.voice or message.video_note
        )
        mime_type = getattr(media, "mime_type", None)
        filename = getattr(media, "file_name", None)
        if message.photo:
            kind = MediaKind.IMAGE
            filename = filename or f"photo_{media.file_unique_id}.jpg"
            mime_type = mime_type or "image/jpeg"
        elif message.audio or message.voice:
            kind = MediaKind.AUDIO
            filename = filename or f"audio_{media.file_unique_id}.ogg"
        elif message.video or message.animation or message.video_note:
            kind = MediaKind.VIDEO
            filename = filename or f"video_{media.file_unique_id}.mp4"
        elif mime_type and mime_type.startswith("image/"):
            kind = MediaKind.IMAGE
        elif mime_type and mime_type.startswith("video/"):
            kind = MediaKind.VIDEO
        elif mime_type and mime_type.startswith("audio/"):
            kind = MediaKind.AUDIO
        else:
            await message.answer("Unsupported file type. Send a photo, video, or audio file.")
            return

        file_size = getattr(media, "file_size", None)
        if file_size is not None and file_size > runtime.media_storage.max_bytes:
            await message.answer(
                f"File is too large. Current per-file limit: "
                f"{runtime.media_storage.max_bytes} bytes."
            )
            return

        suffix = Path(filename).suffix or ".bin"
        temp_path = runtime.settings.data_dir / "tmp" / f"{uuid4().hex}{suffix}"
        try:
            await message.bot.download(media, destination=temp_path)
            asset = runtime.media_library.add_media_file(
                project.id,
                temp_path,
                original_filename=filename,
                kind=kind,
                mime_type=mime_type,
            )
        except Exception as exc:
            await message.answer(
                "I couldn't save that media. It may exceed the host or Telegram "
                f"download limits. Details: {type(exc).__name__}"
            )
            return
        finally:
            temp_path.unlink(missing_ok=True)

        await message.answer(
            f"Saved to {project.title}: {asset.original_filename}\n"
            f"Type: {asset.kind}\nSize: {asset.size_bytes} bytes\n"
            f"Use /media to list project media."
        )

    @router.message(F.text)
    async def text_instruction(message: Message) -> None:
        if not await allowed(message):
            return
        await message.answer(
            "Instruction received. Project management and media storage are available; "
            "the editing engine and AI planner are still under development."
        )

    return router
