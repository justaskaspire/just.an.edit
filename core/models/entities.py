"""Core project, media, timeline, and render-job data models.

These models describe application state only. They do not perform file I/O,
media processing, database access, or FFmpeg command execution.
"""

from datetime import datetime, timezone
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
    duration_seconds: float | None = Field(default=None, gt=0)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    frame_rate: float | None = Field(default=None, gt=0)
    video_codec: str | None = None
    audio_codec: str | None = None
    has_audio: bool | None = None
    created_at: AwareDatetime = Field(default_factory=utc_now)


class Clip(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    asset_id: UUID
    timeline_start: float = Field(ge=0)
    source_in: float = Field(default=0, ge=0)
    source_out: float = Field(gt=0)
    playback_rate: float = Field(default=1.0, gt=0, le=16)

    @model_validator(mode="after")
    def validate_source_range(self) -> "Clip":
        if self.source_out <= self.source_in:
            raise ValueError("source_out must be greater than source_in")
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


class Timeline(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    frame_rate: float = Field(default=30.0, gt=0, le=240)
    duration_seconds: float = Field(default=0, ge=0)
    tracks: list[Track] = Field(default_factory=list)


class RenderJob(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    status: RenderStatus = RenderStatus.QUEUED
    progress_percent: float = Field(default=0, ge=0, le=100)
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
