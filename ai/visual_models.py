"""Validated visual observations returned by an optional vision model."""
from pydantic import BaseModel, ConfigDict, Field


class VisualFrameAnalysis(BaseModel):
    """A cautious description of one extracted frame, not a verified fact record."""

    model_config = ConfigDict(extra="forbid")

    timestamp_seconds: float = Field(ge=0)
    description: str = Field(min_length=1, max_length=500)
    visible_subjects: list[str] = Field(default_factory=list, max_length=12)
    activity: str | None = Field(default=None, max_length=160)
    setting: str | None = Field(default=None, max_length=160)
    mood: str | None = Field(default=None, max_length=80)
    composition: str | None = Field(default=None, max_length=160)
    confidence: float = Field(ge=0, le=1)
    uncertainty_notes: list[str] = Field(default_factory=list, max_length=8)


class StoryboardVisualAnalysis(BaseModel):
    """Model output for a bounded set of storyboard frames."""

    model_config = ConfigDict(extra="forbid")

    frames: list[VisualFrameAnalysis] = Field(max_length=6)
    overall_summary: str = Field(min_length=1, max_length=600)
    editing_opportunities: list[str] = Field(default_factory=list, max_length=8)
