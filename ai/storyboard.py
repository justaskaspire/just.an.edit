"""Create compact, reviewable storyboard candidates from scene timestamps."""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ai.scene_analyzer import SceneBoundary


class StoryboardScene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=1)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    keyframe_seconds: float = Field(ge=0)


class AssetStoryboard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID
    filename: str
    duration_seconds: float
    detected_boundaries: int = Field(ge=0)
    scenes: list[StoryboardScene] = Field(default_factory=list)
    note: str


class StoryboardGenerator:
    """Choose representative timestamps; does not extract or save image files."""

    def __init__(self, *, max_scenes_per_asset: int = 12) -> None:
        if max_scenes_per_asset <= 0:
            raise ValueError("max_scenes_per_asset must be positive")
        self.max_scenes_per_asset = max_scenes_per_asset

    def generate(
        self,
        asset_id: UUID,
        filename: str,
        duration_seconds: float,
        boundaries: list[SceneBoundary],
    ) -> AssetStoryboard:
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be positive")

        points = [0.0]
        for boundary in boundaries:
            timestamp = boundary.timestamp_seconds
            if 0 < timestamp < duration_seconds and timestamp > points[-1]:
                points.append(timestamp)
        points.append(duration_seconds)

        intervals = list(zip(points[:-1], points[1:]))
        if len(intervals) > self.max_scenes_per_asset:
            # Evenly sample the detected intervals for a compact storyboard.
            last = len(intervals) - 1
            indexes = [
                round(i * last / (self.max_scenes_per_asset - 1))
                for i in range(self.max_scenes_per_asset)
            ] if self.max_scenes_per_asset > 1 else [0]
            intervals = [intervals[index] for index in indexes]

        scenes = [
            StoryboardScene(
                index=index,
                start_seconds=start,
                end_seconds=end,
                keyframe_seconds=(start + end) / 2,
            )
            for index, (start, end) in enumerate(intervals, start=1)
        ]
        note = (
            "Keyframe timestamps are midpoint candidates only; no image was extracted. "
            "Scene boundaries indicate visual changes, not semantic scene understanding."
        )
        return AssetStoryboard(
            asset_id=asset_id,
            filename=filename,
            duration_seconds=duration_seconds,
            detected_boundaries=len([
                b for b in boundaries if 0 < b.timestamp_seconds < duration_seconds
            ]),
            scenes=scenes,
            note=note,
        )
