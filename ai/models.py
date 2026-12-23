"""Validated, provider-neutral models used by the AI editing planner."""
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from core.models import Timeline


class Pace(StrEnum):
    SLOW = "slow"
    NORMAL = "normal"
    FAST = "fast"


class EditingIntent(BaseModel):
    """A normalized editing brief; unknown creative details stay unset."""

    model_config = ConfigDict(extra="forbid")

    original_instruction: str = Field(min_length=1, max_length=4000)
    style: str | None = Field(default=None, max_length=80)
    pace: Pace = Pace.NORMAL
    target_duration_seconds: float | None = Field(default=None, gt=0, le=3600, allow_inf_nan=False)
    include_music: bool | None = None
    include_captions: bool | None = None
    transition: str | None = Field(default=None, max_length=40)
    aspect_ratio: str | None = Field(default=None, max_length=20)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    unresolved_questions: list[str] = Field(default_factory=list, max_length=10)


class MediaAnalysis(BaseModel):
    """Technical facts from stored metadata, not visual scene recognition."""

    model_config = ConfigDict(extra="forbid")

    asset_id: UUID
    filename: str
    kind: str
    duration_seconds: float | None = Field(default=None, allow_inf_nan=False)
    width: int | None = None
    height: int | None = None
    frame_rate: float | None = Field(default=None, allow_inf_nan=False)
    has_audio: bool | None = None
    observations: list[str] = Field(default_factory=list)


class PlanningWarning(BaseModel):
    code: str
    message: str


class EditingPlan(BaseModel):
    """Generated plan; the /ai handler validates and saves its timeline revision."""

    project_id: UUID
    intent: EditingIntent
    timeline: Timeline
    summary: str
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[PlanningWarning] = Field(default_factory=list)
