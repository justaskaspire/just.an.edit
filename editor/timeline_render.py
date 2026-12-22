"""Timeline-aware video, image, audio, and timed caption rendering.

Supports ordered video/image compositing, source and dedicated audio tracks,
clip volume/mute/fades, timeline placement, basic mixing, captions, and dissolves.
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
        unsupported_tracks = [
            track for track in timeline.tracks
            if track.kind == TrackKind.EFFECT
            and not track.hidden and not track.muted and track.clips
        ]
        if unsupported_tracks:
            raise EditingEngineError(
                "Active effect tracks are not rendered yet. Remove or mute them before rendering."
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
        audio_sources: list[tuple[Path, object]] = []
        for track in active_video_tracks:
            if track.kind != TrackKind.VIDEO:
                continue
            for clip in sorted(track.clips, key=lambda item: (item.timeline_start, item.id.hex)):
                asset = asset_map.get(clip.asset_id)
                if asset is None or asset.kind != MediaKind.VIDEO:
                    raise EditingEngineError("A timeline clip references missing or non-video media.")
                path = self.storage.resolve(asset.storage_key)
                info = self.ffmpeg.probe(path)
                if info.has_audio and not clip.audio_muted and not track.muted:
                    audio_sources.append((path, clip))
                if clip.source_out > info.duration_seconds + 1e-3:
                    raise EditingEngineError(
                        f"Clip source range exceeds the actual media duration: {asset.original_filename}"
                    )
                resolved.append((path, clip, info.frame_rate, track.order, dissolve_by_target.get(clip.id), False))

        for track in sorted(timeline.tracks, key=lambda item: (item.order, item.id.hex)):
            if track.kind != TrackKind.AUDIO or track.hidden or track.muted:
                continue
            for clip in sorted(track.clips, key=lambda item: (item.timeline_start, item.id.hex)):
                if clip.audio_muted:
                    continue
                asset = asset_map.get(clip.asset_id)
                if asset is None or asset.kind != MediaKind.AUDIO:
                    raise EditingEngineError("An audio-track clip references missing or non-audio media.")
                path = self.storage.resolve(asset.storage_key)
                if not path.is_file():
                    raise EditingEngineError(f"Audio media file is missing: {asset.original_filename}")
                audio_sources.append((path, clip))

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
            self._render(resolved, audio_sources, timeline, output)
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

    def _render(
        self,
        clips: list[tuple[Path, object, float, int, float | None, bool]],
        audio_sources: list[tuple[Path, object]],
        timeline: Timeline,
        output: Path,
    ) -> None:
        if not self.ffmpeg.ffmpeg_path:
            raise EditingEngineError("FFmpeg was not found on PATH.")
        fps = max(1, min(60, round(timeline.frame_rate)))
        width, height = 1280, 720
        duration = timeline.duration_seconds
        output.parent.mkdir(parents=True, exist_ok=True)
        args = [
            self.ffmpeg.ffmpeg_path, "-hide_banner", "-y",
            "-f", "lavfi", "-i",
            f"color=c=black:s={width}x{height}:r={fps}:d={duration:.6f}",
        ]
        for path, _, _, _, _, is_image in clips:
            if is_image:
                args.extend(["-loop", "1", "-framerate", str(fps)])
            args.extend(["-i", str(path.resolve())])

        # Each audio source gets a separate input so source-video audio can be
        # trimmed independently from the visual filter graph.
        audio_input_indexes = []
        for path, _ in audio_sources:
            audio_input_indexes.append(len(clips) + 1 + len(audio_input_indexes))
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

        caption_file = output.with_suffix(".captions.ass")
        if timeline.captions:
            self._write_ass_captions(timeline, caption_file)
            escaped_caption_path = (
                str(caption_file.resolve())
                .replace("\\", "\\\\")
                .replace(":", "\\:")
                .replace("'", "\\'")
            )
            filters.append(
                f"[{previous_label}]ass=filename='{escaped_caption_path}'[captioned]"
            )
            previous_label = "captioned"

        filters.append(f"[{previous_label}]trim=duration={duration:.6f},setpts=PTS-STARTPTS[outv]")

        audio_labels = []
        for index, ((_, clip), input_index) in enumerate(zip(audio_sources, audio_input_indexes)):
            label = f"a{index}"
            speed = float(clip.playback_rate)
            atempo = []
            while speed > 2.0:
                atempo.append("atempo=2.0")
                speed /= 2.0
            while speed < 0.5:
                atempo.append("atempo=0.5")
                speed /= 0.5
            atempo.append(f"atempo={speed:.8f}")
            timeline_start = float(clip.timeline_start)
            clip_duration = float(clip.timeline_duration)
            source_in = float(clip.source_in)
            source_out = float(clip.source_out)
            volume = float(clip.audio_volume)
            audio_filter = (
                f"[{input_index}:a:0]atrim=start={source_in:.6f}:end={source_out:.6f},"
                "asetpts=PTS-STARTPTS,"
                + ",".join(atempo)
                + f",volume={volume:.6f}"
            )
            fade_in = float(clip.audio_fade_in_seconds)
            fade_out = float(clip.audio_fade_out_seconds)
            if fade_in > 0:
                audio_filter += f",afade=t=in:st=0:d={fade_in:.6f}"
            if fade_out > 0:
                audio_filter += (
                    f",afade=t=out:st={max(0.0, clip_duration - fade_out):.6f}:"
                    f"d={fade_out:.6f}"
                )
            delay_ms = max(0, round(timeline_start * 1000))
            audio_filter += f",adelay={delay_ms}:all=1,apad,atrim=duration={duration:.6f}[{label}]"
            filters.append(audio_filter)
            audio_labels.append(f"[{label}]")

        output_args = ["-map", "[outv]"]
        if audio_labels:
            filters.append(
                "".join(audio_labels)
                + f"amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=0,"
                + f"atrim=duration={duration:.6f},asetpts=PTS-STARTPTS[outa]"
            )
            output_args.extend(["-map", "[outa]", "-c:a", "aac", "-b:a", "128k"])
        else:
            output_args.append("-an")

        output.parent.mkdir(parents=True, exist_ok=True)
        args.extend([
            "-filter_complex", ";".join(filters),
            *output_args, "-t", f"{duration:.6f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-f", "mp4", str(output),
        ])
        try:
            self.ffmpeg._run(args, timeout=self.ffmpeg.timeout_seconds)
            if not output.is_file() or output.stat().st_size == 0:
                raise EditingEngineError("FFmpeg finished without producing a valid timeline render.")
        finally:
            caption_file.unlink(missing_ok=True)

    @staticmethod
    def _write_ass_captions(timeline: Timeline, destination: Path) -> None:
        """Write timed captions as ASS text; user text is escaped, never treated as filter syntax."""
        def ass_time(seconds: float) -> str:
            total = max(0, round(seconds * 100))
            hours, remainder = divmod(total, 360000)
            minutes, remainder = divmod(remainder, 6000)
            whole_seconds, centiseconds = divmod(remainder, 100)
            return f"{hours}:{minutes:02d}:{whole_seconds:02d}.{centiseconds:02d}"

        def ass_color(value: str) -> str:
            hex_value = value.lstrip("#")
            red, green, blue = hex_value[0:2], hex_value[2:4], hex_value[4:6]
            return f"&H00{blue}{green}{red}&"

        lines = [
            "[Script Info]",
            "ScriptType: v4.00+",
            "PlayResX: 1280",
            "PlayResY: 720",
            "WrapStyle: 2",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Default,DejaVu Sans,28,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,2,40,40,36,1",
            "Style: Box,DejaVu Sans,28,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,3,8,0,2,40,40,36,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
        alignments = {"bottom": 2, "center": 5, "top": 8}
        for caption in sorted(timeline.captions, key=lambda item: (item.start_seconds, item.id.hex)):
            text = (
                caption.text.replace("\\", "\\\\")
                .replace("{", "\\{")
                .replace("}", "\\}")
                .replace("\r\n", "\\N")
                .replace("\n", "\\N")
                .replace("\r", "\\N")
            )
            style = "Box" if caption.background_color is not None else "Default"
            override = (
                f"{{\\an{alignments[str(caption.position)]}"
                f"\\fs{caption.font_size}"
                f"\\c{ass_color(caption.text_color)}"
                + (
                    f"\\4c{ass_color(caption.background_color)}"
                    if caption.background_color is not None else ""
                )
                + "}"
            )
            lines.append(
                f"Dialogue: 0,{ass_time(caption.start_seconds)},{ass_time(caption.end_seconds)},"
                f"{style},,0,0,0,,{override}{text}"
            )
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
