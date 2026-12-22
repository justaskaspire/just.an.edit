"""Create a conservative, review-only shot sequence from detected scenes.

The first pass uses explicit pacing heuristics and scene boundaries. It does not
claim to understand story meaning or automatically modify the editable timeline.
"""
from __future__ import annotations

import math
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ai.models import EditingIntent, Pace, PlanningWarning
from ai.storyboard import AssetStoryboard


class ShotDecision(BaseModel):
    """One proposed source range; this is a recommendation, not an applied edit."""

    model_config = ConfigDict(extra="forbid")

    asset_id: UUID
    asset_name: str = Field(min_length=1, max_length=255)
    scene_index: int = Field(ge=1)
    source_in_seconds: float = Field(ge=0, allow_inf_nan=False)
    source_out_seconds: float = Field(gt=0, allow_inf_nan=False)
    timeline_start_seconds: float = Field(ge=0, allow_inf_nan=False)
    duration_seconds: float = Field(gt=0, allow_inf_nan=False)
    action: Literal["keep_scene", "trim_to_pace"]
    rationale: str = Field(min_length=1, max_length=240)
    visual_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    suggested_role: Literal["opening", "development", "transition", "ending", "unspecified"] = "unspecified"


class CreativeDecisionPlan(BaseModel):
    """Reviewable shot sequence produced by deterministic editorial heuristics."""

    model_config = ConfigDict(extra="forbid")

    pace: Pace
    target_duration_seconds: float | None = Field(default=None, gt=0, le=3600, allow_inf_nan=False)
    estimated_duration_seconds: float = Field(ge=0, allow_inf_nan=False)
    decisions: list[ShotDecision] = Field(max_length=24)
    warnings: list[PlanningWarning] = Field(default_factory=list)
    method_note: str = Field(min_length=1, max_length=500)
    visual_context: str | None = Field(default=None, max_length=600)
    visual_opportunities: list[str] = Field(default_factory=list, max_length=8)


class CreativeDecisionPlanner:
    """Build a paced shot proposal without saving, rendering, or inventing content."""

    # Initial editorial defaults, not universal filmmaking rules.
    PACE_TARGET_SECONDS = {
        Pace.FAST: 2.5,
        Pace.NORMAL: 4.0,
        Pace.SLOW: 6.0,
    }
    MAX_DECISIONS = 24

    def plan(
        self,
        storyboards: list[AssetStoryboard],
        intent: EditingIntent,
        *,
        visual_analysis=None,
    ) -> CreativeDecisionPlan:
        pace_target = self.PACE_TARGET_SECONDS[intent.pace]
        visual_by_frame_id = {}
        if visual_analysis is not None:
            visual_by_frame_id = {
                frame.frame_id: frame
                for frame in visual_analysis.frames
                if frame.frame_id
            }
        scene_items = []
        original_order = 0
        for storyboard in storyboards:
            for scene in storyboard.scenes:
                frame_id = f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}"
                frame = visual_by_frame_id.get(frame_id)
                available_scores = []
                if frame is not None:
                    if frame.story_relevance_score is not None:
                        available_scores.append(frame.story_relevance_score)
                    if frame.visual_interest_score is not None:
                        available_scores.append(frame.visual_interest_score)
                score = sum(available_scores) / len(available_scores) if available_scores else None
                scene_items.append((score, original_order, storyboard, scene, frame))
                original_order += 1
        # Model-scored scenes are ranked first; unscored scenes retain source order.
        # Python's stable sort preserves original order for equal scores.
        if any(item[0] is not None for item in scene_items):
            scene_items.sort(key=lambda item: (item[0] is None, -(item[0] or 0), item[1]))
        else:
        remaining = intent.target_duration_seconds
        cursor = 0.0
        decisions: list[ShotDecision] = []
        warnings: list[PlanningWarning] = []

        for score, _, storyboard, scene, visual_frame in scene_items:
                if len(decisions) >= self.MAX_DECISIONS:
                    warnings.append(PlanningWarning(
                        code="shot_plan_limit",
                        message="The shot proposal is limited to 24 decisions; later scenes need review.",
                    ))
                    break
                if remaining is not None and remaining <= 1e-9:
                    break

                scene_duration = scene.end_seconds - scene.start_seconds
                if (
                    not math.isfinite(scene_duration)
                    or scene_duration <= 0
                    or not math.isfinite(scene.keyframe_seconds)
                ):
                    warnings.append(PlanningWarning(
                        code="invalid_scene_range",
                        message=f"Skipped scene {scene.index} from {storyboard.filename}: invalid scene timing.",
                    ))
                    continue

                selected_duration = min(scene_duration, pace_target)
                if remaining is not None:
                    selected_duration = min(selected_duration, remaining)
                if not math.isfinite(selected_duration) or selected_duration <= 0:
                    continue

                # Center the proposed trim around the storyboard's representative
                # keyframe, while keeping the source range inside the detected scene.
                latest_start = scene.end_seconds - selected_duration
                proposed_start = scene.keyframe_seconds - selected_duration / 2
                source_start = min(max(proposed_start, scene.start_seconds), latest_start)
                source_end = source_start + selected_duration
                if (
                    not math.isfinite(source_start)
                    or not math.isfinite(source_end)
                    or source_start < scene.start_seconds
                    or source_end > scene.end_seconds + 1e-9
                    or source_end <= source_start
                ):
                    warnings.append(PlanningWarning(
                        code="unsafe_scene_trim",
                        message=f"Skipped scene {scene.index} from {storyboard.filename}: proposed trim was outside the scene.",
                    ))
                    continue

                trimmed = selected_duration + 1e-9 < scene_duration
                if trimmed:
                    rationale = (
                        f"Trimmed to the {pace_target:.1f}s {intent.pace.value}-pace guideline "
                        "and centered the range around the representative keyframe."
                    )
                else:
                    rationale = "Kept the complete detected scene because it fits the selected pace guideline."

                decisions.append(ShotDecision(
                    asset_id=storyboard.asset_id,
                    asset_name=storyboard.filename,
                    scene_index=scene.index,
                    source_in_seconds=source_start,
                    source_out_seconds=source_end,
                    timeline_start_seconds=cursor,
                    duration_seconds=selected_duration,
                    action="trim_to_pace" if trimmed else "keep_scene",
                    rationale=(
                        rationale + (
                            f" Visual model score: {score:.2f}; subjective frame-level suggestion."
                            if score is not None else ""
                        )
                    )[:240],
                    visual_score=score,
                    suggested_role=(visual_frame.suggested_role if visual_frame is not None else "unspecified"),
                ))
                cursor += selected_duration
                if remaining is not None:
                    remaining = max(0.0, remaining - selected_duration)
            if remaining is not None and remaining <= 1e-9:
                break
            if len(decisions) >= self.MAX_DECISIONS:
                break

        if not decisions:
            warnings.append(PlanningWarning(
                code="no_scene_decisions",
                message="No detected storyboard scenes were available for a shot proposal.",
            ))
        if intent.target_duration_seconds is not None and cursor + 1e-6 < intent.target_duration_seconds:
            warnings.append(PlanningWarning(
                code="shot_target_unmet",
                message=(
                    f"Detected scenes support a {cursor:.1f}s shot proposal, "
                    f"short of the requested {intent.target_duration_seconds:.1f}s."
                ),
            ))

        visual_context = None
        visual_opportunities: list[str] = []
        if visual_analysis is not None:
            visual_context = visual_analysis.overall_summary
            visual_opportunities = list(visual_analysis.editing_opportunities)

        return CreativeDecisionPlan(
            pace=intent.pace,
            target_duration_seconds=intent.target_duration_seconds,
            estimated_duration_seconds=cursor,
            decisions=decisions,
            warnings=warnings,
            method_note=(
                "This is a deterministic, review-only proposal. Pace guidelines are initial "
                "heuristics (fast 2.5s, normal 4s, slow 6s per shot), not universal rules. "
                "Trims are centered on representative scene keyframes; no story meaning, "
                "motion quality, or best moment is inferred. When visual scores exist, scenes are "
                "ranked by the mean of available frame-level relevance/interest scores; this is "
                "a subjective model suggestion, not an objective quality measure."
            ),
            visual_context=visual_context,
            visual_opportunities=visual_opportunities,
        )
