"""Validated visual observations returned by an optional vision model."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class VisualFrameAnalysis(BaseModel):
    """A cautious description of one extracted frame, not a verified fact record."""

    model_config = ConfigDict(extra="forbid")

    frame_id: str = Field(min_length=1, max_length=100)
    timestamp_seconds: float = Field(ge=0, allow_inf_nan=False)
    description: str = Field(min_length=1, max_length=500)
    visible_subjects: list[str] = Field(default_factory=list, max_length=12)
    activity: str | None = Field(default=None, max_length=160)
    setting: str | None = Field(default=None, max_length=160)
    mood: str | None = Field(default=None, max_length=80)
    composition: str | None = Field(default=None, max_length=160)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    story_relevance_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    visual_interest_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    suggested_role: Literal["opening", "development", "transition", "ending", "unspecified"] = "unspecified"
    continuity_group: str | None = Field(default=None, min_length=1, max_length=60)
    uncertainty_notes: list[str] = Field(default_factory=list, max_length=8)


class StoryboardVisualAnalysis(BaseModel):
    """Model output for a bounded set of storyboard frames."""

    model_config = ConfigDict(extra="forbid")

    frames: list[VisualFrameAnalysis] = Field(min_length=1, max_length=6)
    overall_summary: str = Field(min_length=1, max_length=600)
    editing_opportunities: list[str] = Field(default_factory=list, max_length=8)


    @model_validator(mode="after")
    def validate_text_limits(self) -> "StoryboardVisualAnalysis":
        for frame in self.frames:
            if any(len(item) > 120 for item in frame.visible_subjects):
                raise ValueError("Visible-subject labels must not exceed 120 characters.")
            if any(len(item) > 240 for item in frame.uncertainty_notes):
                raise ValueError("Uncertainty notes must not exceed 240 characters.")
        if any(len(item) > 240 for item in self.editing_opportunities):
            raise ValueError("Editing opportunities must not exceed 240 characters.")
        return self
