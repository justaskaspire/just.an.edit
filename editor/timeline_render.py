"""Timeline-aware, video and still-image rendering for the first supported timeline subset.

Supports ordered video/image-track compositing, video trims and playback speed,
clip placement, black gaps, and constrained video dissolves. Audio tracks and other
transition styles remain unsupported.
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
    """Render supported video and still-image tracks from a saved project timeline."""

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
        unsupported = [
            item for item in timeline.transitions
            if str(getattr(item.kind, "value", item.kind)).lower() != "dissolve"
        ]
        if unsupported:
            kinds = ", ".join(sorted({
                str(getattr(item.kind, "value", item.kind)).lower()
                for item in unsupported
            }))
            raise EditingEngineError(
                f"These transition types are not supported yet: {kinds}. Dissolve is supported."
            )

        active_video_tracks = sorted(
            (
                track for track in timeline.tracks
                if track.kind in {TrackKind.VIDEO, TrackKind.IMAGE} and not track.hidden and not track.muted
            ),
            key=lambda item: (item.order, item.id.hex),
        )
        other_active_clips = [
            clip
            for track in timeline.tracks
            if track.kind not in {TrackKind.VIDEO, TrackKind.IMAGE} and not track.hidden and not track.muted
            for clip in track.clips
        ]
        if other_active_clips:
            raise EditingEngineError(
                "This renderer currently supports video and image tracks only. Active audio, text, and effect tracks are not rendered yet."
            )
        if not active_video_tracks or not any(track.clips for track in active_video_tracks):
            raise EditingEngineError("Add a clip to a visible video track before rendering.")

        asset_map = {asset.id: asset for asset in assets}
        clips_by_id = {
            clip.id: (track, clip)
            for track in active_video_tracks if track.kind == TrackKind.VIDEO for clip in track.clips
        }
        dissolve_by_target: dict[object, float] = {}
        for transition in timeline.transitions:
            source = clips_by_id.get(transition.from_clip_id)
            target = clips_by_id.get(transition.to_clip_id)
            if source is None or target is None or source[0].id != target[0].id:
                raise EditingEngineError("Dissolve transitions must connect visible clips on one video track.")
            source_clip, target_clip = source[1], target[1]
            overlap_start = max(source_clip.timeline_start, target_clip.timeline_start)
            overlap_end = min(
                source_clip.timeline_start + source_clip.timeline_duration,
                target_clip.timeline_start + target_clip.timeline_duration,
            )
            if abs(target_clip.timeline_start - overlap_start) > 1e-6:
                raise EditingEngineError(
                    "Dissolve currently requires the incoming clip to begin at the overlap start."
                )
            if source_clip.timeline_start >= target_clip.timeline_start:
                raise EditingEngineError("Dissolve direction must go from an earlier clip to a later clip.")
            if transition.duration_seconds > overlap_end - overlap_start + 1e-6:
                raise EditingEngineError("Dissolve duration exceeds the clips' overlap.")
            if target_clip.id in dissolve_by_target:
                raise EditingEngineError("Only one dissolve may target a clip.")
            dissolve_by_target[target_clip.id] = transition.duration_seconds

        resolved: list[tuple[Path, object, float, int, float | None, bool]] = []
        for track in active_video_tracks:
            if track.kind != TrackKind.VIDEO:
                continue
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
                resolved.append((path, clip, info.frame_rate, track.order, dissolve_by_target.get(clip.id), False))

        for track in active_video_tracks:
            if track.kind != TrackKind.IMAGE:
                continue
            for clip in sorted(track.clips, key=lambda item: (item.timeline_start, item.id.hex)):
                asset = asset_map.get(clip.asset_id)
                if asset is None or asset.kind != MediaKind.IMAGE:
                    raise EditingEngineError("An image-track clip references missing or non-image media.")
                path = self.storage.resolve(asset.storage_key)
                if not path.is_file():
                    raise EditingEngineError(f"Image media file is missing: {asset.original_filename}")
                resolved.append((path, clip, timeline.frame_rate, track.order, None, True))
        resolved.sort(key=lambda item: (item[3], item[1].timeline_start, item[1].id.hex))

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

    def _render(self, clips: list[tuple[Path, object, float, int, float | None, bool]], timeline: Timeline, output: Path) -> None:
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
        for path, _, _, _, _, is_image in clips:
            if is_image:
                args.extend(["-loop", "1", "-framerate", str(fps)])
            args.extend(["-i", str(path.resolve())])

        filters = ["[0:v]format=yuv420p[base0]"]
        previous_label = "base0"
        for index, (_, clip, _, _, dissolve_duration, is_image) in enumerate(clips):
            label = f"clip{index}"
            next_label = f"base{index + 1}"
            start = float(clip.source_in)
            end = float(clip.source_out)
            speed = float(clip.playback_rate)
            timeline_start = float(clip.timeline_start)
            timeline_end = timeline_start + float(clip.timeline_duration)
            alpha = (
                f",format=yuva420p,fade=t=in:st={timeline_start:.6f}:"
                f"d={dissolve_duration:.6f}:alpha=1"
                if dissolve_duration is not None else ""
            )
            pixel_format = "yuva420p" if dissolve_duration is not None else "yuv420p"
            if is_image:
                source_filter = (
                    f"[{index + 1}:v:0]trim=duration={float(clip.timeline_duration):.6f},"
                    f"setpts=PTS-STARTPTS+{timeline_start:.6f}/TB"
                )
            else:
                source_filter = (
                    f"[{index + 1}:v:0]trim=start={start:.6f}:end={end:.6f},"
                    f"setpts=(PTS-STARTPTS)/{speed:.8f}+{timeline_start:.6f}/TB"
                )
            filters.append(
                f"{source_filter},fps={fps},"
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
                f"{alpha},format={pixel_format}[{label}]"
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
