"""Create a conservative, review-only shot sequence from detected scenes."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping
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
    diversity_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    suggested_role: Literal["opening", "development", "transition", "ending", "unspecified"] = "unspecified"
    continuity_group: str | None = Field(default=None, min_length=1, max_length=60)
    motion_activity_level: Literal["low", "moderate", "high"] | None = None
    motion_sample_count: int | None = Field(default=None, ge=0, le=1200)


class TransitionSuggestion(BaseModel):
    """A review-only transition idea between two proposed shots."""

    model_config = ConfigDict(extra="forbid")

    from_asset_name: str = Field(min_length=1, max_length=255)
    from_scene_index: int = Field(ge=1)
    to_asset_name: str = Field(min_length=1, max_length=255)
    to_scene_index: int = Field(ge=1)
    kind: Literal["cut", "dissolve"]
    duration_seconds: float = Field(ge=0, le=2, allow_inf_nan=False)
    rationale: str = Field(min_length=1, max_length=240)
    requires_overlap: bool = False
    renderer_supported: bool = True


class AudioCutSuggestion(BaseModel):
    """A possible cut alignment to a local audio-energy transient; never applied."""

    model_config = ConfigDict(extra="forbid")

    after_shot_index: int = Field(ge=1, le=23)
    current_cut_seconds: float = Field(ge=0, allow_inf_nan=False)
    suggested_cut_seconds: float = Field(ge=0, allow_inf_nan=False)
    marker_strength: float = Field(ge=0, allow_inf_nan=False)
    offset_seconds: float = Field(ge=0, le=0.35, allow_inf_nan=False)
    rationale: str = Field(min_length=1, max_length=240)


class CreativeDecisionPlan(BaseModel):
    """Reviewable shot sequence produced by deterministic editorial heuristics."""

    model_config = ConfigDict(extra="forbid")

    pace: Pace
    target_duration_seconds: float | None = Field(default=None, gt=0, le=3600, allow_inf_nan=False)
    estimated_duration_seconds: float = Field(ge=0, allow_inf_nan=False)
    decisions: list[ShotDecision] = Field(max_length=24)
    transition_suggestions: list[TransitionSuggestion] = Field(default_factory=list, max_length=23)
    audio_cut_suggestions: list[AudioCutSuggestion] = Field(default_factory=list, max_length=23)
    warnings: list[PlanningWarning] = Field(default_factory=list)
    method_note: str = Field(min_length=1, max_length=1000)
    visual_context: str | None = Field(default=None, max_length=600)
    visual_opportunities: list[str] = Field(default_factory=list, max_length=8)


class CreativeDecisionPlanner:
    """Build a paced shot proposal without saving, rendering, or inventing content."""

    PACE_TARGET_SECONDS = {
        Pace.FAST: 2.5,
        Pace.NORMAL: 4.0,
        Pace.SLOW: 6.0,
    }
    MAX_DECISIONS = 24
    # This is a conservative policy threshold for an uncalibrated model-reported
    # confidence value, not a claim that the value is statistically calibrated.
    MIN_VISUAL_CONFIDENCE_FOR_PLANNING = 0.5
    MAX_VISUAL_SCORE_DISAGREEMENT = 0.5

    def plan(
        self,
        storyboards: list[AssetStoryboard],
        intent: EditingIntent,
        *,
        visual_analysis=None,
        audio_energy_markers=None,
        motion_activity_by_scene=None,
    ) -> CreativeDecisionPlan:
        pace_target = self.PACE_TARGET_SECONDS[intent.pace]
        warnings: list[PlanningWarning] = []
        expected_frame_timestamps = {
            f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}": scene.keyframe_seconds
            for storyboard in storyboards
            for scene in storyboard.scenes
        }
        expected_frame_ids = set(expected_frame_timestamps)
        visual_by_frame_id = {}
        low_confidence_frame_count = 0
        unknown_visual_frame_count = 0
        timestamp_mismatch_count = 0
        duplicate_visual_frame_ids: set[str] = set()
        if visual_analysis is not None:
            candidate_frames = {}
            for frame in visual_analysis.frames:
                if not frame.frame_id:
                    continue
                if frame.frame_id not in expected_frame_ids:
                    unknown_visual_frame_count += 1
                    continue
                if frame.frame_id in candidate_frames:
                    duplicate_visual_frame_ids.add(frame.frame_id)
                    continue
                candidate_frames[frame.frame_id] = frame

            # Ambiguous duplicate references are excluded entirely. Choosing one
            # would silently trust whichever response happened to appear first.
            for frame_id, frame in candidate_frames.items():
                if frame_id in duplicate_visual_frame_ids:
                    continue
                if abs(frame.timestamp_seconds - expected_frame_timestamps[frame_id]) > 0.05:
                    timestamp_mismatch_count += 1
                    continue
                if frame.confidence < self.MIN_VISUAL_CONFIDENCE_FOR_PLANNING:
                    low_confidence_frame_count += 1
                    continue
                visual_by_frame_id[frame_id] = frame

        scene_items = []
        conflicting_score_count = 0
        original_order = 0
        for storyboard in storyboards:
            for scene in storyboard.scenes:
                frame_id = f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}"
                frame = visual_by_frame_id.get(frame_id)
                scores = []
                score_conflict = False
                if frame is not None:
                    story_score = frame.story_relevance_score
                    interest_score = frame.visual_interest_score
                    if story_score is not None and interest_score is not None:
                        score_conflict = (
                            abs(story_score - interest_score)
                            >= self.MAX_VISUAL_SCORE_DISAGREEMENT
                        )
                    if not score_conflict:
                        if story_score is not None:
                            scores.append(story_score)
                        if interest_score is not None:
                            scores.append(interest_score)
                if score_conflict:
                    conflicting_score_count += 1
                score = round(sum(scores) / len(scores), 2) if scores else None
                scene_items.append((score, original_order, storyboard, scene, frame, score_conflict))
                original_order += 1

        if low_confidence_frame_count:
            warnings.append(PlanningWarning(
                code="low_confidence_visual_evidence",
                message=(
                    f"{low_confidence_frame_count} visual frame(s) reported confidence below "
                    f"{self.MIN_VISUAL_CONFIDENCE_FOR_PLANNING:.2f}; those frames were excluded "
                    "from role ranking, visual scoring, diversity, and continuity suggestions."
                ),
            ))
        if unknown_visual_frame_count:
            warnings.append(PlanningWarning(
                code="unknown_visual_frame_reference",
                message=(
                    f"{unknown_visual_frame_count} visual frame result(s) referenced an ID that "
                    "does not belong to this preview's storyboard; those results were ignored."
                ),
            ))
        if duplicate_visual_frame_ids:
            warnings.append(PlanningWarning(
                code="duplicate_visual_frame_reference",
                message=(
                    f"{len(duplicate_visual_frame_ids)} storyboard frame ID(s) had duplicate "
                    "visual results; all results for those IDs were ignored as ambiguous."
                ),
            ))
        if timestamp_mismatch_count:
            warnings.append(PlanningWarning(
                code="visual_frame_timestamp_mismatch",
                message=(
                    f"{timestamp_mismatch_count} visual result(s) had timestamps more than "
                    "0.05 seconds from their referenced storyboard frame; those results were ignored."
                ),
            ))
        if conflicting_score_count:
            warnings.append(PlanningWarning(
                code="conflicting_visual_scores",
                message=(
                    f"{conflicting_score_count} frame(s) had story-relevance and visual-interest "
                    f"scores differing by at least {self.MAX_VISUAL_SCORE_DISAGREEMENT:.2f}; "
                    "their combined visual score was withheld, while other observations remain "
                    "subjective model suggestions."
                ),
            ))

        if motion_activity_by_scene is None:
            motion_by_scene = {}
        elif isinstance(motion_activity_by_scene, Mapping):
            motion_by_scene = motion_activity_by_scene
        else:
            motion_by_scene = {}
            warnings.append(PlanningWarning(
                code="invalid_motion_evidence_map",
                message=(
                    "Local motion evidence was not supplied as a scene-keyed mapping; "
                    "all motion evidence was ignored and baseline pacing was retained."
                ),
            ))

        def motion_sort_rank(storyboard, scene):
            measurement = motion_by_scene.get((storyboard.asset_id, scene.index))
            if measurement is None:
                return 3
            level = measurement.get("level") if isinstance(measurement, dict) else getattr(measurement, "level", None)
            samples = measurement.get("sample_count") if isinstance(measurement, dict) else getattr(measurement, "sample_count", None)
            if (
                not isinstance(level, str)
                or level not in {"low", "moderate", "high"}
                or not isinstance(samples, int)
                or isinstance(samples, bool)
                or not 3 <= samples <= 1200
            ):
                return 3
            return {"high": 0, "moderate": 1, "low": 2}[level]

        # Compose a suggested arc from model-assigned roles, then rank within each role.
        # Visual score remains primary. Local activity is only a tie-breaker for equal,
        # non-null visual scores; it is never treated as a quality or action score.
        role_order = {
            "opening": 0,
            "development": 1,
            "unspecified": 2,
            "transition": 3,
            "ending": 4,
        }
        if any(item[4] is not None for item in scene_items):
            scene_items.sort(
                key=lambda item: (
                    role_order.get(item[4].suggested_role, 2) if item[4] is not None else 2,
                    item[0] is None,
                    -(item[0] or 0),
                    motion_sort_rank(item[2], item[3]) if item[0] is not None else 3,
                    item[1],
                )
            )

        remaining = intent.target_duration_seconds
        cursor = 0.0
        decisions: list[ShotDecision] = []

        # Flag repeated model wording for human review; wording similarity is not
        # proof that two shots show the same content, so never remove or reorder them.
        description_groups: dict[str, list[tuple[str, int]]] = {}
        for _, _, storyboard, scene, frame, _ in scene_items:
            if frame is None:
                continue
            normalized = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", frame.description.lower())).strip()
            if normalized:
                description_groups.setdefault(normalized, []).append((storyboard.filename, scene.index))
        # A model-assigned continuity label is only a tentative grouping. If
        # observations within one asset/group vary, surface that for human review;
        # do not assume the variation is an error or split/reorder the shots.
        continuity_observations: dict[tuple[UUID, str], dict[str, set[str]]] = {}
        continuity_subject_frames: dict[tuple[UUID, str], list[set[str]]] = {}
        for _, _, storyboard, scene, frame, _ in scene_items:
            if frame is None or not frame.continuity_group:
                continue
            key = (storyboard.asset_id, frame.continuity_group)
            fields = continuity_observations.setdefault(
                key, {"activity": set(), "setting": set()}
            )
            for field in ("activity", "setting"):
                value = getattr(frame, field)
                normalized = re.sub(
                    r"\s+", " ",
                    re.sub(r"[^a-z0-9]+", " ", (value or "").lower())
                ).strip()
                if normalized:
                    fields[field].add(normalized)
            subject_labels = {
                re.sub(
                    r"\s+", " ",
                    re.sub(r"[^a-z0-9]+", " ", label.lower())
                ).strip()
                for label in frame.visible_subjects
            }
            subject_labels.discard("")
            if subject_labels:
                continuity_subject_frames.setdefault(key, []).append(subject_labels)

        varied_groups = [
            (key, fields) for key, fields in continuity_observations.items()
            if any(len(values) > 1 for values in fields.values())
        ]
        if varied_groups:
            warnings.append(PlanningWarning(
                code="continuity_observation_variance",
                message=(
                    f"{len(varied_groups)} tentative continuity group(s) contain differing "
                    "activity or setting descriptions. This may reflect real scene changes "
                    "or an unreliable group label; continuity was not assumed as fact."
                ),
            ))

        subject_variance_groups = []
        for key, frames in continuity_subject_frames.items():
            if len(frames) < 2:
                continue
            if any(
                not left.intersection(right)
                for index, left in enumerate(frames)
                for right in frames[index + 1:]
            ):
                subject_variance_groups.append(key)
        if subject_variance_groups:
            warnings.append(PlanningWarning(
                code="continuity_subject_variance",
                message=(
                    f"{len(subject_variance_groups)} tentative continuity group(s) contain "
                    "non-overlapping visible-subject labels across frames. Subjects may enter, "
                    "leave, or be described differently; this is not proof of an identity change."
                ),
            ))

        repeated_groups = [items for items in description_groups.values() if len(items) > 1]
        if repeated_groups:
            repeated_count = sum(len(items) - 1 for items in repeated_groups)
            warnings.append(PlanningWarning(
                code="repeated_visual_descriptions",
                message=(
                    f"{repeated_count} scene(s) share identical normalized visual-description "
                    "wording. Review these shots for repetition; matching wording does not "
                    "prove the footage is visually identical, and no shots were removed."
                ),
            ))

        # Be explicit when the available frame analysis cannot support a narrative arc.
        # Missing roles are never invented; the source-order fallback remains visible.
        if visual_analysis is not None and scene_items:
            matched_frames = [item[4] for item in scene_items if item[4] is not None]
            if len(matched_frames) < len(scene_items):
                warnings.append(PlanningWarning(
                    code="partial_visual_coverage",
                    message=(
                        f"Visual role analysis matched {len(matched_frames)} of "
                        f"{len(scene_items)} detected scenes; unmatched scenes retain "
                        "their source-order position after role-ranked scenes."
                    ),
                ))
            assigned_roles = {
                frame.suggested_role for frame in matched_frames
                if frame.suggested_role != "unspecified"
            }
            if len(assigned_roles) < 2:
                warnings.append(PlanningWarning(
                    code="limited_role_evidence",
                    message=(
                        "Fewer than two distinct narrative roles were suggested. "
                        "The proposed sequence should not be treated as a verified story arc."
                    ),
                ))
            if "opening" not in assigned_roles:
                warnings.append(PlanningWarning(
                    code="opening_role_unavailable",
                    message="No scene was confidently suggested as an opening; no opening shot was invented.",
                ))
            if "ending" not in assigned_roles:
                warnings.append(PlanningWarning(
                    code="ending_role_unavailable",
                    message="No scene was confidently suggested as an ending; no ending shot was invented.",
                ))

        previous_visual_frame = None

        def descriptor_value(value):
            if value is None:
                return None
            normalized = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value.lower())).strip()
            return normalized or None

        def diversity_between(previous, current):
            if previous is None or current is None:
                return None
            comparisons = []
            previous_subjects = {
                descriptor_value(item) for item in previous.visible_subjects
                if descriptor_value(item)
            }
            current_subjects = {
                descriptor_value(item) for item in current.visible_subjects
                if descriptor_value(item)
            }
            if previous_subjects and current_subjects:
                comparisons.append(previous_subjects != current_subjects)
            for field in ("activity", "setting", "composition"):
                left = descriptor_value(getattr(previous, field))
                right = descriptor_value(getattr(current, field))
                if left is not None and right is not None:
                    comparisons.append(left != right)
            if not comparisons:
                return None
            return round(sum(comparisons) / len(comparisons), 2)

        for score, _, storyboard, scene, visual_frame, _ in scene_items:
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

            # Apply small, explicit role-based timing variation only when a visual
            # role was actually supplied. These are review heuristics, not motion-aware cuts.
            role = visual_frame.suggested_role if visual_frame is not None else "unspecified"
            role_multiplier = {
                "opening": 1.15,
                "development": 1.0,
                "unspecified": 1.0,
                "transition": 0.85,
                "ending": 1.15,
            }.get(role, 1.0)
            role_pace_target = pace_target * role_multiplier
            motion = motion_by_scene.get((storyboard.asset_id, scene.index))
            motion_level = None
            motion_samples = None
            motion_multiplier = 1.0
            if motion is not None:
                motion_level = motion.get("level") if isinstance(motion, dict) else getattr(motion, "level", None)
                motion_samples = motion.get("sample_count") if isinstance(motion, dict) else getattr(motion, "sample_count", None)
                if (
                    not isinstance(motion_level, str)
                    or motion_level not in {"low", "moderate", "high"}
                    or not isinstance(motion_samples, int)
                    or isinstance(motion_samples, bool)
                    or not 3 <= motion_samples <= 1200
                ):
                    motion_level = None
                    motion_samples = None
                    warnings.append(PlanningWarning(
                        code="insufficient_motion_evidence",
                        message=f"Scene {scene.index} from {storyboard.filename} has insufficient local motion samples; baseline pacing was retained.",
                    ))
                else:
                    motion_multiplier = {"low": 1.05, "moderate": 1.0, "high": 0.90}[motion_level]
            motion_pace_target = role_pace_target * motion_multiplier
            selected_duration = min(scene_duration, motion_pace_target)
            if remaining is not None:
                selected_duration = min(selected_duration, remaining)
            if not math.isfinite(selected_duration) or selected_duration <= 0:
                continue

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
                    f"Trimmed to {motion_pace_target:.1f}s {intent.pace.value}-pace "
                    "role guideline; keyframe-centered."
                )
            else:
                rationale = "Kept complete scene within selected role guideline."

            # Keep rationale compact at composition time. Never slice completed
            # text: all caveats must remain readable and fit the schema limit.
            if score is not None:
                rationale += f" Visual score {score:.2f}; subjective."
            if motion_level is not None:
                rationale += (
                    f" Motion {motion_level} ({motion_samples} samples); "
                    "weak pacing signal only."
                )
                if score is not None:
                    rationale += " Activity only breaks equal visual-score ties."

            diversity_score = diversity_between(previous_visual_frame, visual_frame)

            decisions.append(ShotDecision(
                asset_id=storyboard.asset_id,
                asset_name=storyboard.filename,
                scene_index=scene.index,
                source_in_seconds=source_start,
                source_out_seconds=source_end,
                timeline_start_seconds=cursor,
                duration_seconds=selected_duration,
                action="trim_to_pace" if trimmed else "keep_scene",
                rationale=rationale,
                visual_score=score,
                diversity_score=diversity_score,
                suggested_role=(
                    visual_frame.suggested_role if visual_frame is not None else "unspecified"
                ),
                continuity_group=(
                    visual_frame.continuity_group if visual_frame is not None else None
                ),
                motion_activity_level=motion_level,
                motion_sample_count=motion_samples,
            ))
            previous_visual_frame = visual_frame
            cursor += selected_duration
            if remaining is not None:
                remaining = max(0.0, remaining - selected_duration)

        transition_suggestions: list[TransitionSuggestion] = []
        for previous, current in zip(decisions, decisions[1:]):
            # Model-generated group labels are local to a source asset.
            # Reusing the same text in two different videos is not evidence of
            # continuity between those videos.
            same_visual_group = (
                previous.asset_id == current.asset_id
                and previous.continuity_group is not None
                and previous.continuity_group == current.continuity_group
            )
            use_dissolve = intent.pace == Pace.SLOW and not same_visual_group
            if use_dissolve:
                duration = min(0.5, previous.duration_seconds * 0.25, current.duration_seconds * 0.25)
                rationale = (
                    "A gentle dissolve is suggested for the slower pace. "
                    "This is an editorial idea, not a measured visual compatibility result."
                )
            elif same_visual_group:
                duration = 0.0
                rationale = (
                    "A direct cut is suggested to preserve the tentatively matched visual "
                    "continuity; the group label is not proof of continuity."
                )
            else:
                duration = 0.0
                rationale = (
                    "A direct cut is the conservative default because visual compatibility "
                    "between these shots is unknown."
                )
            transition_suggestions.append(TransitionSuggestion(
                from_asset_name=previous.asset_name,
                from_scene_index=previous.scene_index,
                to_asset_name=current.asset_name,
                to_scene_index=current.scene_index,
                kind="dissolve" if use_dissolve else "cut",
                duration_seconds=duration,
                rationale=rationale,
                requires_overlap=use_dissolve,
                renderer_supported=True,
            ))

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

        # Match internal shot boundaries to nearby local energy transients.
        # Preview-only assumption: soundtrack begins at timeline zero.
        audio_cut_suggestions: list[AudioCutSuggestion] = []
        valid_markers = []
        if audio_energy_markers is None:
            audio_markers = []
        elif isinstance(audio_energy_markers, (list, tuple)):
            audio_markers = audio_energy_markers
        else:
            audio_markers = []
            warnings.append(PlanningWarning(
                code="invalid_audio_evidence_collection",
                message=(
                    "Local audio-energy evidence was not supplied as a list or tuple; "
                    "all audio markers were ignored and no beat-alignment suggestions were made."
                ),
            ))
        for marker in audio_markers:
            timestamp = marker.get("timestamp_seconds") if isinstance(marker, dict) else getattr(marker, "timestamp_seconds", None)
            strength = marker.get("strength") if isinstance(marker, dict) else getattr(marker, "strength", None)
            if (
                isinstance(timestamp, (int, float))
                and not isinstance(timestamp, bool)
                and isinstance(strength, (int, float))
                and not isinstance(strength, bool)
                and math.isfinite(timestamp) and timestamp >= 0
                and math.isfinite(strength) and strength >= 0
            ):
                valid_markers.append((float(timestamp), float(strength)))
        valid_markers.sort(key=lambda item: item[0])
        used_marker_indexes = set()
        unmatched_cuts = 0
        for index, (_, current) in enumerate(zip(decisions, decisions[1:]), start=1):
            cut_time = current.timeline_start_seconds
            candidates = [
                (abs(timestamp - cut_time), marker_index, timestamp, strength)
                for marker_index, (timestamp, strength) in enumerate(valid_markers)
                if marker_index not in used_marker_indexes
                and abs(timestamp - cut_time) <= 0.35
            ]
            if not candidates:
                unmatched_cuts += 1
                continue
            offset, marker_index, timestamp, strength = min(candidates)
            offset = round(offset, 3)
            used_marker_indexes.add(marker_index)
            audio_cut_suggestions.append(AudioCutSuggestion(
                after_shot_index=index,
                current_cut_seconds=cut_time,
                suggested_cut_seconds=timestamp,
                marker_strength=strength,
                offset_seconds=offset,
                rationale=(
                    "Nearby audio-energy transient candidate; soundtrack start is assumed "
                    "to be timeline zero. Review manually; this is not a confirmed beat."
                ),
            ))
        if audio_energy_markers and len(decisions) > 1 and not audio_cut_suggestions:
            warnings.append(PlanningWarning(
                code="audio_alignment_evidence_weak",
                message=(
                    "No audio-energy candidates were close enough to proposed cuts; "
                    "the original pace-based shot timing was retained."
                ),
            ))
        elif unmatched_cuts and audio_cut_suggestions:
            warnings.append(PlanningWarning(
                code="partial_audio_alignment",
                message=(
                    f"Audio-energy candidates matched {len(audio_cut_suggestions)} of "
                    f"{len(decisions) - 1} proposed cuts; unmatched cuts retain their original timing."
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
            transition_suggestions=transition_suggestions,
            audio_cut_suggestions=audio_cut_suggestions,
            warnings=warnings,
            method_note=(
                "Deterministic, review-only proposal. Pace values (fast 2.5s, normal 4s, "
                "slow 6s) are heuristics. A still frame cannot establish motion or no story meaning. "
                "Visual role and frame scores are subjective suggestions, not verified continuity "
                "or story meaning; continuity labels are compared only within the same source asset, "
                "and diversity labels are not quality scores. Role-based "
                "timing is not motion-aware timing without at least three valid local samples; "
                "when available, low/moderate/high activity applies only a small pacing heuristic, "
                "not action recognition or a quality score. Audio alignment uses nearby energy transients, "
                "not confirmed beats, and assumes soundtrack start at timeline zero; suggestions "
                "never move cuts or change the requested overall pace."
            ),
            visual_context=visual_context,
            visual_opportunities=visual_opportunities,
        )
