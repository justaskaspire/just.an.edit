"""Owner-only Telegram handlers for project management and media intake."""

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    FSInputFile,
    Message,
)

from bot.security import is_owner
from ai.director import DirectorBrain
from ai.render_quality import RenderQualityInspector
from core.models import MediaKind, ProjectStatus, TrackKind, TransitionKind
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
            "Use /help to see project commands. Upload media after selecting a project.",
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
            "/track add <video|image|audio> <name> — add a track\n"
            "/timeline — inspect the active timeline\n"
            "/timeline add|move|trim|split|remove ... — edit clips\n"
            "/timeline transition <from_id> <to_id> <kind> <seconds> — add transition\n"
            "/ai <instruction> — direct, render, and deliver an AI edit\n"
            "/ai --visual <instruction> — allow up to six small frames to be sent to free vision AI\n"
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
                f"• {asset.original_filename} — {asset.kind}, {asset.size_bytes} bytes\\n  ID: {asset.id}"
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


    @router.message(Command("track"))
    async def track_command(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        project = current_project()
        parts = (command.args or "").split(maxsplit=2)
        if project is None:
            await message.answer("Create or select a project first.")
            return
        if len(parts) < 3 or parts[0].lower() != "add":
            await message.answer("Usage: /track add <video|image|audio> <track name>")
            return
        try:
            kind = TrackKind(parts[1].lower())
            if kind not in {TrackKind.VIDEO, TrackKind.IMAGE, TrackKind.AUDIO}:
                raise ValueError
            track = runtime.timeline_editor.create_track(project.id, kind, parts[2])
        except (ValueError, TypeError) as exc:
            await message.answer(f"Could not create track: {exc or 'unsupported track kind'}")
            return
        await message.answer(f"Track created: {track.name} ({track.kind})\\nID: {track.id}")

    @router.message(Command("timeline"))
    async def timeline_command(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create or select a project first.")
            return
        parts = (command.args or "").split()
        try:
            if not parts:
                timeline = runtime.timeline_editor.get_timeline(project.id)
                lines = [
                    f"Timeline — {project.title}",
                    f"Frame rate: {timeline.frame_rate:g} fps",
                    f"Duration: {timeline.duration_seconds:.3f}s",
                    f"Tracks: {len(timeline.tracks)} | Transitions: {len(timeline.transitions)}",
                ]
                for track in sorted(timeline.tracks, key=lambda item: item.order):
                    lines.append(f"\\n{track.name} [{track.kind}] | ID: {track.id}")
                    for clip in track.clips:
                        lines.append(
                            f"  Clip: {clip.id} | Asset: {clip.asset_id} | start {clip.timeline_start:.3f}s | "
                            f"source {clip.source_in:.3f}–{clip.source_out:.3f}s | "
                            f"rate {clip.playback_rate:g}x"
                        )
                await message.answer("\n".join(lines))
                return

            action = parts[0].lower()
            if action == "add" and len(parts) in {6, 7}:
                clip = runtime.timeline_editor.add_clip(
                    project.id, UUID(parts[1]), UUID(parts[2]),
                    timeline_start=float(parts[3]), source_in=float(parts[4]),
                    source_out=float(parts[5]),
                    playback_rate=float(parts[6]) if len(parts) == 7 else 1.0,
                )
                await message.answer(f"Clip added.\\nClip ID: {clip.id}")
            elif action == "move" and len(parts) == 3:
                clip = runtime.timeline_editor.move_clip(
                    project.id, UUID(parts[1]), float(parts[2])
                )
                await message.answer(f"Clip moved to {clip.timeline_start:.3f}s.")
            elif action == "trim" and len(parts) == 4:
                clip = runtime.timeline_editor.trim_clip(
                    project.id, UUID(parts[1]),
                    source_in=float(parts[2]), source_out=float(parts[3]),
                )
                await message.answer(
                    f"Clip trimmed to source range {clip.source_in:.3f}–{clip.source_out:.3f}s."
                )
            elif action == "split" and len(parts) == 3:
                left, right = runtime.timeline_editor.split_clip(
                    project.id, UUID(parts[1]), float(parts[2])
                )
                await message.answer(
                    f"Clip split into two clips.\\nLeft: {left.id}\\nRight: {right.id}"
                )
            elif action == "remove" and len(parts) == 2:
                runtime.timeline_editor.remove_clip(project.id, UUID(parts[1]))
                await message.answer("Clip removed from the timeline. The source media remains in the project.")
            elif action == "transition" and len(parts) == 5:
                transition = runtime.timeline_editor.add_transition(
                    project.id, UUID(parts[1]), UUID(parts[2]),
                    kind=TransitionKind(parts[3].lower()),
                    duration_seconds=float(parts[4]),
                )
                await message.answer(
                    f"{transition.kind} transition added ({transition.duration_seconds:.3f}s)."
                )
            else:
                await message.answer(
                    "Timeline commands:\n"
                    "/timeline\n"
                    "/timeline add <asset_id> <track_id> <start> <in> <out> [rate]\n"
                    "/timeline move <clip_id> <start>\n"
                    "/timeline trim <clip_id> <source_in> <source_out>\n"
                    "/timeline split <clip_id> <timeline_position>\n"
                    "/timeline remove <clip_id>\n"
                    "/timeline transition <from_id> <to_id> <dissolve|fade|wipe|dip_to_black> <seconds>\n"
                    "/track add <video|image|audio> <name>"
                )
        except (ValueError, TypeError) as exc:
            await message.answer(f"Timeline edit failed: {exc}")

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

    @router.message(Command("ai"))
    async def ai_plan(message: Message, command: CommandObject) -> None:
        if not await allowed(message):
            return
        project = current_project()
        if project is None:
            await message.answer("Create or select a project first.")
            return
        raw_args = (command.args or "").strip()
        share_frames = False
        if raw_args == "--visual":
            await message.answer("Add your editing instruction after --visual. Example: /ai --visual Make a cinematic travel edit.")
            return
        if raw_args.startswith("--visual "):
            share_frames = True
            instruction = raw_args[len("--visual "):].strip()
        else:
            instruction = raw_args
        if not instruction:
            await message.answer("Tell me what edit you want. Example: /ai Make an emotional cinematic edit.")
            return

        assets = runtime.database.list_media_assets(project.id)
        existing = runtime.timeline_editor.get_timeline(project.id)
        await message.answer(
            "Director: inspecting your uploaded media and building the edit…"
            + ("\nYou explicitly allowed up to six small storyboard frames to be sent to the configured free vision provider." if share_frames else "\nMedia frames will stay on the host; only local scene analysis will be used.")
        )
        try:
            result = await DirectorBrain().direct(
                settings=runtime.settings,
                storage=runtime.media_storage,
                project_id=project.id,
                assets=assets,
                instruction=instruction,
                frame_rate=existing.frame_rate,
                share_frames_externally=share_frames,
            )
            plan = result.plan
            runtime.timeline_editor.replace_timeline(
                project.id,
                plan.timeline,
                note="Applied AI Director edit",
            )
        except (TypeError, ValueError) as exc:
            await message.answer(f"Director could not prepare the edit: {exc}")
            return
        except Exception as exc:
            await message.answer(f"Director stopped safely: {type(exc).__name__}. Your previous timeline was not intentionally replaced.")
            return

        lines = [
            "AI Director finished planning",
            plan.summary,
            f"Text planning: {result.text_provider}",
            f"Cloud vision: {result.visual_provider or 'not used; local scene detection only'}",
            f"Frames analyzed: {result.visual_frame_count}",
            f"Style intent: {plan.intent.style or 'not specified'}",
            f"Pacing: {plan.intent.pace.value}",
            f"Supplied audio bed: {'included' if any(track.kind == TrackKind.AUDIO and track.clips for track in plan.timeline.tracks) else 'not included'}",
        ]
        if result.visual_summary:
            lines.extend(["", "Visual summary:", result.visual_summary])
        if plan.assumptions:
            lines.extend(["", "Director decisions:", *[f"• {item}" for item in plan.assumptions]])
        if plan.warnings:
            lines.extend(["", "Limitations / warnings:", *[f"• {item.message}" for item in plan.warnings]])
        await message.answer("\n".join(lines))
        await message.answer("Rendering the Director's timeline now…")
        try:
            job, output = await asyncio.to_thread(
                runtime.render_service.render_project, project, assets
            )
        except Exception as exc:
            await message.answer(
                f"The AI edit was saved as a timeline revision, but rendering failed: {type(exc).__name__}: {exc}\nYou can retry with /render."
            )
            return
        size_mb = output.stat().st_size / (1024 * 1024)
        expected_audio = any(
            track.kind == TrackKind.AUDIO and track.clips
            for track in plan.timeline.tracks
        )
        try:
            quality = await asyncio.to_thread(
                RenderQualityInspector(runtime.render_service.ffmpeg).inspect,
                output,
                expected_duration_seconds=plan.timeline.duration_seconds,
                expected_audio=expected_audio,
            )
            quality_lines = ["Rendered-file technical check: " + quality.summary]
            quality_lines.extend(f"• {warning}" for warning in quality.warnings)
            await message.answer("\n".join(quality_lines))
        except Exception as exc:
            await message.answer(
                "The render completed, but its additional technical quality check "
                f"was unavailable ({type(exc).__name__}). The renderer's own FFprobe "
                "validation already succeeded."
            )
        try:
            await message.answer_video(
                FSInputFile(output),
                caption=f"AI Director edit complete — {project.title}\nDuration: {plan.timeline.duration_seconds:.1f}s | Size: {size_mb:.1f} MiB",
                supports_streaming=True,
            )
        except Exception as exc:
            await message.answer(
                "The AI edit rendered successfully and is saved on the host, but Telegram could not deliver it "
                f"({type(exc).__name__}). Output size: {size_mb:.1f} MiB."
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
            audio_info = None
            video_info = None
            if kind == MediaKind.AUDIO:
                audio_info = await asyncio.to_thread(
                    runtime.render_service.ffmpeg.probe_audio, temp_path
                )
            elif kind == MediaKind.VIDEO:
                # Video duration and stream metadata are required by timeline
                # validation and the AI editing planner. Probe before adopting
                # the file so unsupported/corrupt media is not saved as unusable.
                video_info = await asyncio.to_thread(
                    runtime.render_service.ffmpeg.probe, temp_path
                )
            asset = runtime.media_library.add_media_file(
                project.id,
                temp_path,
                original_filename=filename,
                kind=kind,
                mime_type=mime_type,
            )
            if audio_info is not None:
                asset = asset.model_copy(update={
                    "duration_seconds": audio_info.duration_seconds,
                    "audio_codec": audio_info.audio_codec,
                    "has_audio": True,
                })
                runtime.database.save_media_asset(asset)
            elif video_info is not None:
                asset = asset.model_copy(update={
                    "duration_seconds": video_info.duration_seconds,
                    "width": video_info.width,
                    "height": video_info.height,
                    "frame_rate": video_info.frame_rate,
                    "video_codec": video_info.video_codec,
                    "audio_codec": video_info.audio_codec,
                    "has_audio": video_info.has_audio,
                })
                runtime.database.save_media_asset(asset)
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
            "Instruction received. Project management and manual timeline editing are available. "
            "The AI editing planner and timeline-based FFmpeg rendering are still under development."
        )

    return router
