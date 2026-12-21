"""Validated editing operations for persisted multitrack timelines.

This service edits timeline data only. It never builds shell commands or invokes
FFmpeg; rendering integration is deliberately deferred until timeline behavior
is stable and covered by tests.
"""

from uuid import UUID

from core.database import Database
from core.models import (
    Clip,
    MediaKind,
    ProjectStatus,
    Timeline,
    TimelineTransition,
    Track,
    TrackKind,
    TransitionKind,
)


class TimelineEditError(ValueError):
    """Raised when a requested timeline operation is invalid."""


class TimelineEditor:
    """Apply frame-aware edits and persist each accepted edit as a revision."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def _load(self, project_id: UUID) -> Timeline:
        project = self.database.get_project(project_id)
        if project is None or project.status != ProjectStatus.ACTIVE:
            raise TimelineEditError("An active project is required")
        timeline = self.database.get_timeline(project_id)
        return timeline or Timeline(project_id=project_id)

    @staticmethod
    def _snap(value: float, frame_rate: float) -> float:
        return round(round(value * frame_rate) / frame_rate, 9)

    def _save(self, timeline: Timeline, note: str) -> Timeline:
        clips = [clip for track in timeline.tracks for clip in track.clips]
        timeline.duration_seconds = max(
            (clip.timeline_start + clip.timeline_duration for clip in clips),
            default=0.0,
        )
        # Revalidate nested lists and cross-clip transition references before
        # writing anything to SQLite.
        validated = Timeline.model_validate(timeline.model_dump(mode="json"))
        self.database.save_timeline_revision(validated, note=note)
        return validated

    def get_timeline(self, project_id: UUID) -> Timeline:
        return self._load(project_id)

    def create_track(
        self, project_id: UUID, kind: TrackKind, name: str
    ) -> Track:
        timeline = self._load(project_id)
        clean_name = name.strip()
        if not clean_name:
            raise TimelineEditError("Track name cannot be empty")
        track = Track(
            kind=kind,
            name=clean_name,
            order=max((item.order for item in timeline.tracks), default=-1) + 1,
        )
        timeline.tracks.append(track)
        self._save(timeline, f"Added {kind.value} track: {clean_name}")
        return track

    def add_clip(
        self,
        project_id: UUID,
        asset_id: UUID,
        track_id: UUID,
        *,
        timeline_start: float,
        source_in: float,
        source_out: float,
        playback_rate: float = 1.0,
    ) -> Clip:
        timeline = self._load(project_id)
        asset = next(
            (item for item in self.database.list_media_assets(project_id)
             if item.id == asset_id),
            None,
        )
        if asset is None:
            raise TimelineEditError("Media asset does not belong to this project")
        track = next((item for item in timeline.tracks if item.id == track_id), None)
        if track is None:
            raise TimelineEditError("Track does not exist")
        expected_kind = {
            MediaKind.VIDEO: TrackKind.VIDEO,
            MediaKind.IMAGE: TrackKind.IMAGE,
            MediaKind.AUDIO: TrackKind.AUDIO,
        }[asset.kind]
        if track.kind != expected_kind:
            raise TimelineEditError(
                f"{asset.kind} media must be placed on a {expected_kind.value} track"
            )
        start = self._snap(timeline_start, timeline.frame_rate)
        in_point = self._snap(source_in, timeline.frame_rate)
        out_point = self._snap(source_out, timeline.frame_rate)
        if asset.duration_seconds is not None and out_point > asset.duration_seconds + 1e-6:
            raise TimelineEditError("Clip source range exceeds the media duration")
        clip = Clip(
            asset_id=asset.id,
            timeline_start=start,
            source_in=in_point,
            source_out=out_point,
            playback_rate=playback_rate,
        )
        track.clips.append(clip)
        self._save(timeline, f"Added clip from {asset.original_filename}")
        return clip

    def _find_clip(self, timeline: Timeline, clip_id: UUID) -> tuple[Track, Clip]:
        for track in timeline.tracks:
            for clip in track.clips:
                if clip.id == clip_id:
                    return track, clip
        raise TimelineEditError("Clip does not exist on this timeline")

    def move_clip(
        self, project_id: UUID, clip_id: UUID, timeline_start: float
    ) -> Clip:
        timeline = self._load(project_id)
        _, clip = self._find_clip(timeline, clip_id)
        if timeline_start < 0:
            raise TimelineEditError("Clip position cannot be negative")
        clip.timeline_start = self._snap(timeline_start, timeline.frame_rate)
        self._save(timeline, "Moved timeline clip")
        return clip

    def trim_clip(
        self,
        project_id: UUID,
        clip_id: UUID,
        *,
        source_in: float,
        source_out: float,
    ) -> Clip:
        timeline = self._load(project_id)
        _, clip = self._find_clip(timeline, clip_id)
        in_point = self._snap(source_in, timeline.frame_rate)
        out_point = self._snap(source_out, timeline.frame_rate)
        if in_point < 0 or out_point <= in_point:
            raise TimelineEditError("Trim range must have source_out greater than source_in")
        asset = next(
            (item for item in self.database.list_media_assets(project_id)
             if item.id == clip.asset_id),
            None,
        )
        if asset is None:
            raise TimelineEditError("Clip references missing project media")
        if asset.duration_seconds is not None and out_point > asset.duration_seconds + 1e-6:
            raise TimelineEditError("Trim range exceeds the media duration")
        clip.source_in = in_point
        clip.source_out = out_point
        self._save(timeline, "Trimmed timeline clip")
        return clip

    def set_clip_audio(
        self, project_id: UUID, clip_id: UUID, **settings: float | bool
    ) -> Clip:
        """Update validated per-clip audio mix settings and save a revision."""
        allowed = {
            "audio_volume", "audio_muted",
            "audio_fade_in_seconds", "audio_fade_out_seconds",
        }
        if not settings or not set(settings).issubset(allowed):
            raise TimelineEditError("Provide one or more supported audio settings")
        timeline = self._load(project_id)
        track, clip = self._find_clip(timeline, clip_id)
        if track.kind not in {TrackKind.VIDEO, TrackKind.AUDIO}:
            raise TimelineEditError("Audio settings are only available for video and audio clips")
        asset = next(
            (item for item in self.database.list_media_assets(project_id)
             if item.id == clip.asset_id),
            None,
        )
        if asset is None or asset.kind not in {MediaKind.VIDEO, MediaKind.AUDIO}:
            raise TimelineEditError("This clip does not contain an audio source")
        try:
            updated = Clip.model_validate({**clip.model_dump(mode="python"), **settings})
        except ValueError as exc:
            raise TimelineEditError(str(exc)) from exc
        clip_index = track.clips.index(clip)
        track.clips[clip_index] = updated
        self._save(timeline, "Updated clip audio settings")
        return updated

    def split_clip(
        self, project_id: UUID, clip_id: UUID, timeline_position: float
    ) -> tuple[Clip, Clip]:
        timeline = self._load(project_id)
        track, clip = self._find_clip(timeline, clip_id)
        split_at = self._snap(timeline_position, timeline.frame_rate)
        clip_start = clip.timeline_start
        clip_end = clip_start + clip.timeline_duration
        frame = 1 / timeline.frame_rate
        if split_at < clip_start + frame - 1e-9 or split_at > clip_end - frame + 1e-9:
            raise TimelineEditError("Split point must be inside the clip, at least one frame from either edge")
        source_split = self._snap(
            clip.source_in + (split_at - clip_start) * clip.playback_rate,
            timeline.frame_rate,
        )
        left = clip.model_copy(update={"source_out": source_split})
        right = Clip(
            asset_id=clip.asset_id,
            timeline_start=split_at,
            source_in=source_split,
            source_out=clip.source_out,
            playback_rate=clip.playback_rate,
        )
        index = track.clips.index(clip)
        track.clips[index:index + 1] = [left, right]
        timeline.transitions = [
            item for item in timeline.transitions
            if item.from_clip_id != clip_id and item.to_clip_id != clip_id
        ]
        self._save(timeline, "Split timeline clip")
        return left, right

    def remove_clip(self, project_id: UUID, clip_id: UUID) -> None:
        timeline = self._load(project_id)
        track, clip = self._find_clip(timeline, clip_id)
        track.clips.remove(clip)
        timeline.transitions = [
            item for item in timeline.transitions
            if item.from_clip_id != clip_id and item.to_clip_id != clip_id
        ]
        self._save(timeline, "Removed timeline clip")

    def add_transition(
        self,
        project_id: UUID,
        from_clip_id: UUID,
        to_clip_id: UUID,
        *,
        kind: TransitionKind,
        duration_seconds: float,
    ) -> TimelineTransition:
        timeline = self._load(project_id)
        from_track, _ = self._find_clip(timeline, from_clip_id)
        to_track, _ = self._find_clip(timeline, to_clip_id)
        if from_track.id != to_track.id:
            raise TimelineEditError("A transition can only connect clips on the same track")
        transition = TimelineTransition(
            track_id=from_track.id,
            from_clip_id=from_clip_id,
            to_clip_id=to_clip_id,
            kind=kind,
            duration_seconds=self._snap(duration_seconds, timeline.frame_rate),
        )
        timeline.transitions.append(transition)
        self._save(timeline, f"Added {kind.value} transition")
        return transition

    def remove_transition(self, project_id: UUID, transition_id: UUID) -> None:
        """Remove one saved transition and persist the updated timeline."""
        timeline = self._load(project_id)
        original_count = len(timeline.transitions)
        timeline.transitions = [
            item for item in timeline.transitions if item.id != transition_id
        ]
        if len(timeline.transitions) == original_count:
            raise TimelineEditError("Transition does not exist on this timeline")
        self._save(timeline, "Removed timeline transition")

    def affected_range_for_clip(
        self, project_id: UUID, clip_id: UUID
    ) -> tuple[float, float]:
        """Return the time span touched by a clip and its directly linked transitions."""
        timeline = self._load(project_id)
        _, clip = self._find_clip(timeline, clip_id)
        related_ids = {clip_id}
        for transition in timeline.transitions:
            if clip_id in {transition.from_clip_id, transition.to_clip_id}:
                related_ids.update({transition.from_clip_id, transition.to_clip_id})
        related = [
            item for track in timeline.tracks for item in track.clips
            if item.id in related_ids
        ]
        return (
            min(item.timeline_start for item in related),
            max(item.timeline_start + item.timeline_duration for item in related),
        )
