""""Core project, media, timeline, and render-job data models.

These models describe application state only. They do not perform file I/O,
media processing, database access, or FFmpeg command execution.
"""

from datetime import datetime, timezone
import math
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DomainModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        use_enum_values=True,
    )


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"
    DELETED = "deleted"


class MediaKind(StrEnum):
    VIDEO = "video"
    IMAGE = "image"
    AUDIO = "audio"


class TrackKind(StrEnum):
    VIDEO = "video"
    IMAGE = "image"
    AUDIO = "audio"
    TEXT = "text"
    EFFECT = "effect"


class TransitionKind(StrEnum):
    DISSOLVE = "dissolve"
    FADE = "fade"
    WIPE = "wipe"
    DIP_TO_BLACK = "dip_to_black"


class CaptionPosition(StrEnum):
    TOP = "top"
    CENTER = "center"
    BOTTOM = "bottom"


class RenderStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ProjectFolder(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=100)
    created_at: AwareDatetime = Field(default_factory=utc_now)


class Project(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    folder_id: UUID | None = None
    title: str = Field(min_length=1, max_length=160)
    status: ProjectStatus = ProjectStatus.ACTIVE
    created_at: AwareDatetime = Field(default_factory=utc_now)
    updated_at: AwareDatetime = Field(default_factory=utc_now)


class MediaAsset(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    kind: MediaKind
    original_filename: str = Field(min_length=1, max_length=255)
    storage_key: str = Field(min_length=1, max_length=512)
    mime_type: str | None = None
    size_bytes: int = Field(ge=0)
    duration_seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    frame_rate: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    video_codec: str | None = None
    audio_codec: str | None = None
    has_audio: bool | None = None
    created_at: AwareDatetime = Field(default_factory=utc_now)


class Clip(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    asset_id: UUID
    timeline_start: float = Field(ge=0, allow_inf_nan=False)
    source_in: float = Field(default=0, ge=0, allow_inf_nan=False)
    source_out: float = Field(gt=0, allow_inf_nan=False)
    playback_rate: float = Field(default=1.0, gt=0, le=16, allow_inf_nan=False)
    audio_volume: float = Field(default=1.0, ge=0, le=2, allow_inf_nan=False)
    audio_muted: bool = False
    audio_fade_in_seconds: float = Field(default=0, ge=0, le=60, allow_inf_nan=False)
    audio_fade_out_seconds: float = Field(default=0, ge=0, le=60, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_source_range(self) -> "Clip":
        if self.source_out <= self.source_in:
            raise ValueError("source_out must be greater than source_in")
        if not math.isfinite(self.source_duration) or not math.isfinite(self.timeline_duration):
            raise ValueError("Clip source and timeline durations must be finite")
        if self.audio_fade_in_seconds + self.audio_fade_out_seconds > self.timeline_duration + 1e-9:
            raise ValueError("Audio fade durations cannot exceed the clip timeline duration")
        return self

    @property
    def source_duration(self) -> float:
        return self.source_out - self.source_in

    @property
    def timeline_duration(self) -> float:
        return self.source_duration / self.playback_rate


class Track(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=100)
    kind: TrackKind
    order: int = Field(default=0, ge=0)
    muted: bool = False
    hidden: bool = False
    clips: list[Clip] = Field(default_factory=list)


class TimelineTransition(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    track_id: UUID
    from_clip_id: UUID
    to_clip_id: UUID
    kind: TransitionKind = TransitionKind.DISSOLVE
    duration_seconds: float = Field(gt=0, le=10, allow_inf_nan=False)


class Caption(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    text: str = Field(min_length=1, max_length=500)
    start_seconds: float = Field(ge=0, allow_inf_nan=False)
    end_seconds: float = Field(gt=0, allow_inf_nan=False)
    position: CaptionPosition = CaptionPosition.BOTTOM
    font_size: int = Field(default=28, ge=12, le=72)
    text_color: str = Field(default="#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    background_color: str | None = Field(default="#000000", pattern=r"^#[0-9A-Fa-f]{6}$")

    @model_validator(mode="after")
    def validate_caption_range(self) -> "Caption":
        if self.end_seconds <= self.start_seconds:
            raise ValueError("Caption end time must be after its start time")
        return self


class Timeline(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    frame_rate: float = Field(default=30.0, gt=0, le=240, allow_inf_nan=False)
    duration_seconds: float = Field(default=0, ge=0, allow_inf_nan=False)
    tracks: list[Track] = Field(default_factory=list)
    transitions: list[TimelineTransition] = Field(default_factory=list)
    captions: list[Caption] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_timeline_graph(self) -> "Timeline":
        track_ids = [track.id for track in self.tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ValueError("Timeline track IDs must be unique")
        clips = [clip for track in self.tracks for clip in track.clips]
        for clip in clips:
            if not math.isfinite(clip.timeline_start + clip.timeline_duration):
                raise ValueError("Clip timeline end must be finite")
        clip_ids = [clip.id for clip in clips]
        if len(clip_ids) != len(set(clip_ids)):
            raise ValueError("Timeline clip IDs must be unique")
        tracks_by_id = {track.id: track for track in self.tracks}
        clips_by_id = {clip.id: (track, clip) for track in self.tracks for clip in track.clips}
        transition_pairs = set()
        for transition in self.transitions:
            source = clips_by_id.get(transition.from_clip_id)
            target = clips_by_id.get(transition.to_clip_id)
            if source is None or target is None:
                raise ValueError("Transition references a clip that is not on the timeline")
            if transition.from_clip_id == transition.to_clip_id:
                raise ValueError("A transition must connect two different clips")
            if transition.track_id not in tracks_by_id or source[0].id != transition.track_id or target[0].id != transition.track_id:
                raise ValueError("Transition clips must belong to the transition track")
            pair = (transition.from_clip_id, transition.to_clip_id)
            if pair in transition_pairs:
                raise ValueError("Duplicate transition between the same clips")
            transition_pairs.add(pair)
            first, second = source[1], target[1]
            overlap = min(first.timeline_start + first.timeline_duration,
                          second.timeline_start + second.timeline_duration) - max(first.timeline_start, second.timeline_start)
            if overlap + 1e-9 < transition.duration_seconds:
                raise ValueError("Transition duration exceeds the clips' timeline overlap")
        caption_ids = [caption.id for caption in self.captions]
        if len(caption_ids) != len(set(caption_ids)):
            raise ValueError("Timeline caption IDs must be unique")
        if any(caption.end_seconds > self.duration_seconds + 1e-6 for caption in self.captions):
            raise ValueError("Caption timing exceeds the timeline duration")
        return self


class RenderJob(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    status: RenderStatus = RenderStatus.QUEUED
    progress_percent: float = Field(default=0, ge=0, le=100, allow_inf_nan=False)
    output_storage_key: str | None = None
    error_message: str | None = Field(default=None, max_length=2000)
    created_at: AwareDatetime = Field(default_factory=utc_now)
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None


class ProjectRevision(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    revision_number: int = Field(ge=1)
    timeline_snapshot: dict[str, Any]
    note: str | None = Field(default=None, max_length=500)
    created_at: AwareDatetime = Field(default_factory=utc_now)
