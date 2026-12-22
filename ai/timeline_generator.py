"""Create a conservative, editable first-draft timeline from project assets."""
from uuid import UUID

from core.models import (
    Clip, MediaAsset, MediaKind, Timeline, Track, TrackKind,
)
from ai.models import EditingIntent, EditingPlan, Pace, PlanningWarning


class TimelineGenerator:
    """Build a sequential draft only; never persist or execute it automatically."""

    IMAGE_HOLD_SECONDS = 3.5

    def generate(
        self,
        project_id: UUID,
        assets: list[MediaAsset],
        intent: EditingIntent,
        *,
        frame_rate: float = 30.0,
    ) -> EditingPlan:
        project_assets = [asset for asset in assets if asset.project_id == project_id]
        visual_assets = [asset for asset in project_assets if asset.kind in {MediaKind.VIDEO, MediaKind.IMAGE}]
        audio_assets = [asset for asset in project_assets if asset.kind == MediaKind.AUDIO]
        if not visual_assets:
            raise ValueError("Add at least one video or image to this project before planning.")

        warnings: list[PlanningWarning] = []
        assumptions: list[str] = ["Visual assets are placed in their existing media-library order."]
        if intent.pace == Pace.FAST:
            assumptions.append("Fast pacing is recorded as creative intent; automatic shot trimming is not implemented yet.")
        elif intent.pace == Pace.SLOW:
            assumptions.append("Slow pacing is recorded as creative intent; automatic shot trimming is not implemented yet.")

        video_track = Track(name="AI draft — main visuals", kind=TrackKind.VIDEO, order=0)
        image_track = Track(name="AI draft — still images", kind=TrackKind.IMAGE, order=1)
        audio_track = Track(name="AI draft — background audio", kind=TrackKind.AUDIO, order=2)
        cursor = 0.0
        remaining = intent.target_duration_seconds

        for asset in visual_assets:
            if remaining is not None and remaining <= 0:
                break
            if asset.kind == MediaKind.VIDEO:
                if asset.duration_seconds is None or asset.duration_seconds <= 0:
                    warnings.append(PlanningWarning(code="missing_duration", message=f"Skipped {asset.original_filename}: video duration is unknown."))
                    continue
                source_duration = asset.duration_seconds
                if remaining is not None:
                    source_duration = min(source_duration, remaining)
                clip = Clip(asset_id=asset.id, timeline_start=cursor, source_in=0, source_out=source_duration)
                video_track.clips.append(clip)
            else:
                source_duration = self.IMAGE_HOLD_SECONDS
                if remaining is not None:
                    source_duration = min(source_duration, remaining)
                # Image clips use a synthetic source range as a duration carrier.
                clip = Clip(asset_id=asset.id, timeline_start=cursor, source_in=0, source_out=source_duration)
                image_track.clips.append(clip)
            cursor += clip.timeline_duration
            if remaining is not None:
                remaining -= clip.timeline_duration

        if not video_track.clips and not image_track.clips:
            raise ValueError("No usable visual assets have known durations.")

        tracks = [video_track, image_track]
        if intent.include_music is True:
            if audio_assets:
                audio_track.clips.append(Clip(
                    asset_id=audio_assets[0].id,
                    timeline_start=0,
                    source_in=0,
                    source_out=min(audio_assets[0].duration_seconds or cursor, cursor),
                ))
                assumptions.append(f"Selected the first available audio asset ({audio_assets[0].original_filename}) as the music candidate.")
                if len(audio_assets) > 1:
                    warnings.append(PlanningWarning(code="multiple_audio_assets", message="Only the first audio asset was selected; other audio choices need review."))
            else:
                warnings.append(PlanningWarning(code="music_unavailable", message="Music was requested, but this project has no audio asset."))
        elif intent.include_music is None and audio_assets:
            warnings.append(PlanningWarning(code="audio_choice_needed", message="Audio assets are available, but the instruction did not say whether to use them."))

        tracks = [track for track in tracks if track.clips]
        if audio_track.clips:
            tracks.append(audio_track)
        duration = max(
            clip.timeline_start + clip.timeline_duration
            for track in tracks for clip in track.clips
        )
        timeline = Timeline(project_id=project_id, frame_rate=frame_rate, duration_seconds=duration, tracks=tracks)
        if intent.include_captions is True:
            warnings.append(PlanningWarning(code="transcript_required", message="Captions were requested, but no transcript was supplied and speech recognition is not implemented."))
        if intent.transition:
            warnings.append(PlanningWarning(code="transition_not_applied", message="The requested transition is recorded but not applied automatically; current draft clips are sequential."))
        if intent.aspect_ratio:
            warnings.append(PlanningWarning(code="aspect_ratio_not_applied", message=f"The requested {intent.aspect_ratio} aspect ratio is recorded but the renderer profile is not changed by this planner."))
        if intent.target_duration_seconds and duration < intent.target_duration_seconds:
            warnings.append(PlanningWarning(code="target_duration_unmet", message=f"Available visual media supports {duration:.1f}s, shorter than the requested {intent.target_duration_seconds:.1f}s."))

        return EditingPlan(
            project_id=project_id,
            intent=intent,
            timeline=timeline,
            summary=f"Prepared a {duration:.1f}-second draft using {sum(len(t.clips) for t in tracks if t.kind in {TrackKind.VIDEO, TrackKind.IMAGE})} visual clips.",
            assumptions=assumptions,
            warnings=warnings,
        )
