"""Safe FFmpeg/FFprobe execution and first-pass video rendering.

Commands are built from validated values and passed as argument arrays; no
shell is involved. Phase 4 intentionally renders video-only output. Audio
mixing, transitions, captions, and advanced timeline semantics follow later.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from uuid import uuid4

from core.database import Database
from core.models import MediaAsset, MediaKind, Project, ProjectStatus, RenderJob, RenderStatus
from core.services.media_storage import MediaStorage
from core.models.entities import utc_now


class EditingEngineError(RuntimeError):
    """A media inspection or rendering operation failed."""


@dataclass(frozen=True, slots=True)
class AudioInfo:
    duration_seconds: float
    audio_codec: str


@dataclass(frozen=True, slots=True)
class VideoInfo:
    duration_seconds: float
    width: int
    height: int
    frame_rate: float
    video_codec: str
    audio_codec: str | None
    has_audio: bool


class FFmpeg:
    def __init__(self, ffmpeg_path: str | None = None, ffprobe_path: str | None = None,
                 timeout_seconds: int = 3600) -> None:
        self.ffmpeg_path = ffmpeg_path or shutil.which("ffmpeg") or ""
        self.ffprobe_path = ffprobe_path or shutil.which("ffprobe") or ""
        self.timeout_seconds = timeout_seconds

    @property
    def available(self) -> bool:
        return bool(self.ffmpeg_path and self.ffprobe_path)

    def version(self) -> str:
        if not self.available:
            raise EditingEngineError("FFmpeg and FFprobe are required but were not found on PATH.")
        result = self._run([self.ffmpeg_path, "-version"], timeout=15)
        return result.stdout.splitlines()[0] if result.stdout else "FFmpeg version unavailable"

    def diagnostics(self) -> dict[str, str | bool]:
        """Report the exact runtime capabilities required by this renderer."""
        result: dict[str, str | bool] = {
            "ffmpeg_found": bool(self.ffmpeg_path),
            "ffprobe_found": bool(self.ffprobe_path),
            "libx264_found": False,
            "ready": False,
        }
        if self.ffmpeg_path:
            try:
                version = self._run([self.ffmpeg_path, "-version"], timeout=15)
                result["ffmpeg_version"] = (
                    version.stdout.splitlines()[0] if version.stdout else "Unknown version"
                )
                encoders = self._run(
                    [self.ffmpeg_path, "-hide_banner", "-encoders"], timeout=20
                ).stdout
                result["libx264_found"] = any(
                    len(line.split()) > 1 and line.split()[1] == "libx264"
                    for line in encoders.splitlines()
                    if line.strip() and "libx264" in line
                )
            except EditingEngineError as exc:
                result["ffmpeg_error"] = str(exc)
        if self.ffprobe_path:
            try:
                probe_version = self._run([self.ffprobe_path, "-version"], timeout=15)
                result["ffprobe_version"] = (
                    probe_version.stdout.splitlines()[0]
                    if probe_version.stdout else "Unknown version"
                )
            except EditingEngineError as exc:
                result["ffprobe_error"] = str(exc)
        result["ready"] = bool(
            result["ffmpeg_found"] and result["ffprobe_found"] and result["libx264_found"]
        )
        return result

    def probe(self, path: str | Path) -> VideoInfo:
        source = Path(path).resolve()
        if not source.is_file():
            raise EditingEngineError("Source media file does not exist.")
        if not self.ffprobe_path:
            raise EditingEngineError("FFprobe was not found on PATH.")
        result = self._run([
            self.ffprobe_path, "-v", "error", "-show_format", "-show_streams",
            "-of", "json", str(source)
        ], timeout=60)
        try:
            payload = json.loads(result.stdout)
            streams = payload.get("streams", [])
            video = next(item for item in streams if item.get("codec_type") == "video")
            audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
            duration = float(video.get("duration") or payload.get("format", {}).get("duration"))
            width, height = int(video["width"]), int(video["height"])
            rate = self._parse_rate(video.get("avg_frame_rate") or video.get("r_frame_rate"))
            if duration <= 0 or width <= 0 or height <= 0 or rate <= 0:
                raise ValueError("invalid media dimensions or duration")
            return VideoInfo(duration, width, height, rate, str(video.get("codec_name", "unknown")),
                             str(audio["codec_name"]) if audio else None, audio is not None)
        except (ValueError, TypeError, KeyError, StopIteration) as exc:
            raise EditingEngineError("FFprobe returned incomplete or unsupported video metadata.") from exc

    def probe_audio(self, path: str | Path) -> AudioInfo:
        """Inspect an audio-only or audio/video file without requiring a video stream."""
        source = Path(path).resolve()
        if not source.is_file():
            raise EditingEngineError("Audio source file does not exist.")
        if not self.ffprobe_path:
            raise EditingEngineError("FFprobe was not found on PATH.")
        result = self._run([
            self.ffprobe_path, "-v", "error", "-show_format", "-show_streams",
            "-of", "json", str(source),
        ], timeout=60)
        try:
            payload = json.loads(result.stdout)
            streams = payload.get("streams", [])
            audio = next(item for item in streams if item.get("codec_type") == "audio")
            duration_value = audio.get("duration") or payload.get("format", {}).get("duration")
            duration = float(duration_value)
            codec = str(audio.get("codec_name") or "unknown")
            if duration <= 0:
                raise ValueError("invalid audio duration")
            return AudioInfo(duration, codec)
        except (ValueError, TypeError, KeyError, StopIteration) as exc:
            raise EditingEngineError("FFprobe returned incomplete or unsupported audio metadata.") from exc

    def render_video_sequence(self, sources: list[tuple[Path, float, float]], output: Path,
                              *, width: int = 1280, height: int = 720, fps: int = 30,
                              crf: int = 26, preset: str = "veryfast") -> Path:
        if not self.ffmpeg_path:
            raise EditingEngineError("FFmpeg was not found on PATH.")
        if not sources:
            raise EditingEngineError("There are no video clips to render.")
        if width < 2 or height < 2 or width > 3840 or height > 2160:
            raise EditingEngineError("Output dimensions must be between 2x2 and 3840x2160.")
        if fps < 1 or fps > 60 or crf < 0 or crf > 51:
            raise EditingEngineError("Invalid frame rate or CRF quality value.")
        if preset not in {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium"}:
            raise EditingEngineError("Unsupported encoding preset.")
        args = [self.ffmpeg_path, "-hide_banner", "-y"]
        for source, start, end in sources:
            resolved = source.resolve()
            if not resolved.is_file() or start < 0 or end <= start:
                raise EditingEngineError("A clip has an invalid source file or trim range.")
            args += ["-i", str(resolved)]
        filters = []
        labels = []
        for index, (_, start, end) in enumerate(sources):
            label = f"v{index}"
            filters.append(
                f"[{index}:v:0]trim=start={start:.6f}:end={end:.6f},"
                f"setpts=PTS-STARTPTS,scale={width}:{height}:"
                f"force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
                f"setsar=1,fps={fps},format=yuv420p[{label}]"
            )
            labels.append(f"[{label}]")
        filters.append("".join(labels) + f"concat=n={len(sources)}:v=1:a=0[outv]")
        output.parent.mkdir(parents=True, exist_ok=True)
        args += ["-filter_complex", ";".join(filters), "-map", "[outv]", "-an",
                 "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
                 "-movflags", "+faststart", "-f", "mp4", str(output)]
        try:
            self._run(args, timeout=self.timeout_seconds)
        except EditingEngineError:
            output.unlink(missing_ok=True)
            raise
        if not output.is_file() or output.stat().st_size == 0:
            output.unlink(missing_ok=True)
            raise EditingEngineError("FFmpeg finished without producing a valid output file.")
        return output

    @staticmethod
    def _parse_rate(value: str | None) -> float:
        if not value or value in {"0/0", "N/A"}:
            return 0.0
        numerator, denominator = value.split("/", 1)
        denominator_value = float(denominator)
        if denominator_value == 0:
            return 0.0
        return float(numerator) / denominator_value

    @staticmethod
    def _run(args: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        except FileNotFoundError as exc:
            raise EditingEngineError("Required FFmpeg executable was not found.") from exc
        except subprocess.TimeoutExpired as exc:
            raise EditingEngineError("Media operation exceeded its time limit.") from exc
        if result.returncode != 0:
            detail = (result.stderr or "Unknown FFmpeg error").strip()
            raise EditingEngineError(detail[-1800:])
        return result


class RenderService:
    """Sequential, project-aware first render path."""
    def __init__(self, database: Database, storage: MediaStorage, output_root: str | Path,
                 ffmpeg: FFmpeg | None = None) -> None:
        self.database = database
        self.storage = storage
        self.output_root = Path(output_root).resolve()
        self.ffmpeg = ffmpeg or FFmpeg()
        self._lock = Lock()

    def inspect_asset(self, asset: MediaAsset) -> VideoInfo:
        if asset.kind != MediaKind.VIDEO:
            raise EditingEngineError("Only video assets can be inspected by this phase's video probe.")
        info = self.ffmpeg.probe(self.storage.resolve(asset.storage_key))
        return info

    def render_project(self, project: Project, assets: list[MediaAsset]) -> tuple[RenderJob, Path]:
        if project.status != ProjectStatus.ACTIVE:
            raise EditingEngineError("Archived projects cannot be rendered.")
        videos = [asset for asset in assets if asset.kind == MediaKind.VIDEO]
        if not videos:
            raise EditingEngineError("Add at least one video to this project before rendering.")
        with self._lock:
            job = RenderJob(project_id=project.id, status=RenderStatus.RUNNING, started_at=utc_now())
            self.database.save_render_job(job)
            output = self.output_root / str(project.id) / f"{uuid4().hex}.mp4"
            try:
                sources = []
                for asset in videos:
                    path = self.storage.resolve(asset.storage_key)
                    info = self.ffmpeg.probe(path)
                    sources.append((path, 0.0, info.duration_seconds))
                self.ffmpeg.render_video_sequence(sources, output)
                # Verify the encoded file is readable before marking success.
                self.ffmpeg.probe(output)
                job.status = RenderStatus.SUCCEEDED
                job.progress_percent = 100
                job.finished_at = utc_now()
                job.output_storage_key = output.relative_to(self.output_root).as_posix()
                self.database.save_render_job(job)
                return job, output
            except Exception as exc:
                job.status = RenderStatus.FAILED
                job.error_message = str(exc)[:2000]
                job.finished_at = utc_now()
                self.database.save_render_job(job)
                output.unlink(missing_ok=True)
                raise
