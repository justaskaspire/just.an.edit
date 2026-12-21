"""Timeline-aware, video-only rendering for the first supported timeline subset.

Supports ordered video-track compositing, trims, playback speed, clip placement,
and black gaps. Transitions and image/audio tracks remain unsupported.
"""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from core.database import Database
from core.models import (
    MediaAsset,
    MediaKind,
    Project,
    ProjectStatus,
    RenderJob,
    RenderStatus,
    Timeline,
    TrackKind,
)
from core.models.entities import utc_now
from core.services.media_storage import MediaStorage
from editor.ffmpeg import EditingEngineError, FFmpeg


class TimelineRenderService:
    """Render the supported video-only subset of a saved project timeline."""

    def __init__(
        self,
        database: Database,
        storage: MediaStorage,
        output_root: str | Path,
        ffmpeg: FFmpeg | None = None,
    ) -> None:
        self.database = database
        self.storage = storage
        self.output_root = Path(output_root).resolve()
        self.ffmpeg = ffmpeg or FFmpeg()

    def render_project(
        self, project: Project, timeline: Timeline, assets: list[MediaAsset]
    ) -> tuple[RenderJob, Path]:
        if project.status != ProjectStatus.ACTIVE:
            raise EditingEngineError("Archived projects cannot be rendered.")
        if timeline.project_id != project.id:
            raise EditingEngineError("Timeline does not belong to this project.")
        if timeline.duration_seconds <= 0:
            raise EditingEngineError("The timeline is empty. Add video clips before rendering.")
        if timeline.transitions:
            raise EditingEngineError(
                "Timeline rendering does not support transitions yet. Remove transitions and retry."
            )

        active_video_tracks = sorted(
            (
                track for track in timeline.tracks
                if track.kind == TrackKind.VIDEO and not track.hidden and not track.muted
            ),
            key=lambda item: (item.order, item.id.hex),
        )
        other_active_clips = [
            clip
            for track in timeline.tracks
            if track.kind != TrackKind.VIDEO and not track.hidden and not track.muted
            for clip in track.clips
        ]
        if other_active_clips:
            raise EditingEngineError(
                "This renderer currently supports video tracks only. Image and audio tracks are not rendered yet."
            )
        if not active_video_tracks or not any(track.clips for track in active_video_tracks):
            raise EditingEngineError("Add a clip to a visible video track before rendering.")

        asset_map = {asset.id: asset for asset in assets}
        resolved: list[tuple[Path, object, float, int]] = []
        for track in active_video_tracks:
            for clip in sorted(track.clips, key=lambda item: (item.timeline_start, item.id.hex)):
                asset = asset_map.get(clip.asset_id)
                if asset is None or asset.kind != MediaKind.VIDEO:
                    raise EditingEngineError("A timeline clip references missing or non-video media.")
                path = self.storage.resolve(asset.storage_key)
                info = self.ffmpeg.probe(path)
                if clip.source_out > info.duration_seconds + 1e-3:
                    raise EditingEngineError(
                        f"Clip source range exceeds the actual media duration: {asset.original_filename}"
                    )
                resolved.append((path, clip, info.frame_rate, track.order))

        job = RenderJob(
            project_id=project.id,
            status=RenderStatus.RUNNING,
            started_at=utc_now(),
        )
        self.database.save_render_job(job)
        output = self.output_root / str(project.id) / f"{uuid4().hex}.mp4"
        try:
            self._render(resolved, timeline, output)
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

    def _render(self, clips: list[tuple[Path, object, float, int]], timeline: Timeline, output: Path) -> None:
        if not self.ffmpeg.ffmpeg_path:
            raise EditingEngineError("FFmpeg was not found on PATH.")
        fps = max(1, min(60, round(timeline.frame_rate)))
        width, height = 1280, 720
        duration = timeline.duration_seconds
        args = [
            self.ffmpeg.ffmpeg_path, "-hide_banner", "-y",
            "-f", "lavfi", "-i",
            f"color=c=black:s={width}x{height}:r={fps}:d={duration:.6f}",
        ]
        for path, _, _, _ in clips:
            args.extend(["-i", str(path.resolve())])

        filters = ["[0:v]format=yuv420p[base0]"]
        previous_label = "base0"
        for index, (_, clip, _, _) in enumerate(clips):
            label = f"clip{index}"
            next_label = f"base{index + 1}"
            start = float(clip.source_in)
            end = float(clip.source_out)
            speed = float(clip.playback_rate)
            timeline_start = float(clip.timeline_start)
            timeline_end = timeline_start + float(clip.timeline_duration)
            filters.append(
                f"[{index + 1}:v:0]trim=start={start:.6f}:end={end:.6f},"
                f"setpts=(PTS-STARTPTS)/{speed:.8f}+{timeline_start:.6f}/TB,fps={fps},"
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                f"format=yuv420p[{label}]"
            )
            filters.append(
                f"[{previous_label}][{label}]overlay=x=0:y=0:"
                f"eof_action=pass:repeatlast=0:shortest=0:"
                f"enable='between(t,{timeline_start:.6f},{timeline_end:.6f})'"
                f"[{next_label}]"
            )
            previous_label = next_label

        filters.append(f"[{previous_label}]trim=duration={duration:.6f},setpts=PTS-STARTPTS[outv]")
        output.parent.mkdir(parents=True, exist_ok=True)
        args.extend([
            "-filter_complex", ";".join(filters),
            "-map", "[outv]", "-an", "-t", f"{duration:.6f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-f", "mp4", str(output),
        ])
        self.ffmpeg._run(args, timeout=self.ffmpeg.timeout_seconds)
        if not output.is_file() or output.stat().st_size == 0:
            raise EditingEngineError("FFmpeg finished without producing a valid timeline render.")
