"""Director orchestration: inspect source media, select shots, and build an executable timeline.

External frame sharing is strictly opt-in per /ai request. Without that flag, all
media inspection stays local and is limited to technical scene boundaries.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
import math
from pathlib import Path
from uuid import UUID

from ai.creative_planner import CreativeDecisionPlan, CreativeDecisionPlanner
from ai.editor_brain import AIEditingBrain
from ai.frame_selection import select_balanced_keyframes
from ai.instruction_interpreter import InstructionInterpreter
from ai.keyframe_extractor import KeyframeExtractor, KeyframeThumbnail
from ai.models import EditingIntent, EditingPlan, Pace, PlanningWarning
from ai.motion_analyzer import LocalMotionAnalyzer, MotionAnalysisError
from ai.providers.base import AIProviderError
from ai.providers.free_policy import is_zero_cost_eligible
from ai.providers.openrouter_vision import OpenRouterVisionProvider
from ai.scene_analyzer import SceneAnalysisError, SceneAnalyzer
from ai.storyboard import AssetStoryboard, StoryboardGenerator, StoryboardScene
from ai.visual_models import StoryboardVisualAnalysis
from core.models import (
    Clip,
    MediaAsset,
    MediaKind,
    Timeline,
    TimelineTransition,
    Track,
    TrackKind,
    TransitionKind,
)


@dataclass(frozen=True, slots=True)
class DirectorResult:
    plan: EditingPlan
    text_provider: str
    visual_provider: str | None
    visual_frame_count: int
    visual_summary: str | None


class DirectorBrain:
    """Coordinate local inspection, optional cloud vision, story decisions, and timeline output."""

    IMAGE_HOLD_SECONDS = 3.5
    MAX_ASSETS = 20
    MAX_SCENES_PER_ASSET = 8
    MAX_ANALYSIS_FRAMES = 6

    async def direct(
        self,
        *,
        settings,
        storage,
        project_id: UUID,
        assets: list[MediaAsset],
        instruction: str,
        frame_rate: float,
        share_frames_externally: bool = False,
    ) -> DirectorResult:
        if not instruction.strip():
            raise ValueError("An editing instruction is required.")

        metadata = [
            {
                "index": index,
                "kind": getattr(asset.kind, "value", str(asset.kind)),
                "duration_seconds": asset.duration_seconds,
                "width": asset.width,
                "height": asset.height,
                "has_audio": asset.has_audio,
            }
            for index, asset in enumerate(assets, start=1)
            if asset.project_id == project_id
        ]
        text_provider = "local deterministic fallback"
        try:
            intent, text_provider = await AIEditingBrain().interpret(
                settings=settings,
                instruction=instruction,
                media_metadata=metadata,
            )
        except AIProviderError:
            intent = InstructionInterpreter().interpret(instruction)

        storyboards, warnings = await asyncio.to_thread(
            self._build_storyboards, storage, assets, project_id
        )
        if not storyboards:
            raise ValueError("No usable video or image assets were found for the Director.")

        motion_by_scene, motion_warnings = await asyncio.to_thread(
            self._analyze_motion, storage, assets, storyboards
        )
        warnings.extend(motion_warnings)

        visual_analysis = None
        visual_provider = None
        visual_frame_count = 0
        if share_frames_externally:
            frames = await asyncio.to_thread(
                self._extract_balanced_frames, storage, assets, storyboards
            )
            visual_frame_count = len(frames)
            if not settings.openrouter_api_key:
                warnings.append(PlanningWarning(
                    code="visual_provider_not_configured",
                    message="Visual analysis was requested, but no OpenRouter API key is configured. No frames were sent.",
                ))
            elif not is_zero_cost_eligible(
                "openrouter",
                settings.openrouter_vision_model,
                billing_enabled=settings.openrouter_paid_billing_enabled,
            ):
                warnings.append(PlanningWarning(
                    code="visual_provider_not_zero_cost",
                    message="Visual analysis was not sent because the configured OpenRouter route is not confirmed as zero-cost.",
                ))
            elif not frames:
                warnings.append(PlanningWarning(
                    code="visual_frames_unavailable",
                    message="No usable storyboard frames could be extracted; local scene analysis was retained.",
                ))
            else:
                try:
                    provider = OpenRouterVisionProvider(
                        settings.openrouter_api_key,
                        model=settings.openrouter_vision_model,
                    )
                    visual_analysis = await provider.analyze_frames(
                        instruction=instruction,
                        frames=frames,
                        response_model=StoryboardVisualAnalysis,
                    )
                    visual_provider = provider.name
                except (AIProviderError, ValueError) as exc:
                    warnings.append(PlanningWarning(
                        code="visual_analysis_failed",
                        message=f"Visual analysis failed safely; local scene evidence was retained ({type(exc).__name__}).",
                    ))
                    visual_frame_count = 0

        creative = CreativeDecisionPlanner().plan(
            storyboards,
            intent,
            visual_analysis=visual_analysis,
            motion_activity_by_scene=motion_by_scene,
        )
        assumptions = [
            "Shot ranges are selected from locally detected scene boundaries; a boundary is not semantic scene understanding.",
            "Local pixel-change activity is sampled at 1 FPS and 64×36 resolution as a weak pacing hint; it does not recognize actions, objects, people, or story meaning.",
        ]
        if visual_analysis is not None:
            assumptions.append(
                f"An explicitly enabled zero-priced OpenRouter vision route analyzed {visual_frame_count} sampled frame(s). Descriptions and scores are model estimates, not verified facts."
            )
        elif not share_frames_externally:
            assumptions.append(
                "No video frames were sent to an external provider. Use /ai --visual <instruction> to explicitly allow up to six small storyboard frames to be analyzed."
            )
        else:
            assumptions.append(
                "External visual analysis was requested but unavailable; the edit uses local scene boundaries without semantic frame descriptions."
            )

        plan = self.build_timeline(
            project_id=project_id,
            assets=assets,
            intent=intent,
            creative=creative,
            frame_rate=frame_rate,
            warnings=warnings,
            assumptions=assumptions,
        )
        return DirectorResult(
            plan=plan,
            text_provider=text_provider,
            visual_provider=visual_provider,
            visual_frame_count=visual_frame_count if visual_provider else 0,
            visual_summary=visual_analysis.overall_summary if visual_analysis else None,
        )

    def _build_storyboards(self, storage, assets, project_id):
        storyboards: list[AssetStoryboard] = []
        warnings: list[PlanningWarning] = []
        candidates = [
            asset for asset in assets
            if asset.project_id == project_id
            and asset.kind in {MediaKind.VIDEO, MediaKind.IMAGE}
        ]
        if len(candidates) > self.MAX_ASSETS:
            warnings.append(PlanningWarning(
                code="asset_analysis_limit",
                message=f"Only the first {self.MAX_ASSETS} visual assets were analyzed to bound CPU and memory use.",
            ))
            candidates = candidates[:self.MAX_ASSETS]

        storyboard_generator = StoryboardGenerator(
            max_scenes_per_asset=self.MAX_SCENES_PER_ASSET
        )
        scene_analyzer = SceneAnalyzer(
            timeout_seconds=12,
            max_boundaries=24,
        )
        for asset in candidates:
            if asset.kind == MediaKind.IMAGE:
                storyboards.append(AssetStoryboard(
                    asset_id=asset.id,
                    filename=asset.original_filename,
                    duration_seconds=self.IMAGE_HOLD_SECONDS,
                    detected_boundaries=0,
                    scenes=[StoryboardScene(
                        index=1,
                        start_seconds=0.0,
                        end_seconds=self.IMAGE_HOLD_SECONDS,
                        keyframe_seconds=0.0,
                    )],
                    note="Still image represented as a 3.5-second shot.",
                ))
                continue

            duration = asset.duration_seconds
            if (
                duration is None
                or not isinstance(duration, (int, float))
                or isinstance(duration, bool)
                or not math.isfinite(duration)
                or duration <= 0
            ):
                warnings.append(PlanningWarning(
                    code="video_duration_unavailable",
                    message=f"Skipped {asset.original_filename}: duration metadata is missing or invalid.",
                ))
                continue
            try:
                path = storage.resolve(asset.storage_key)
                boundaries = scene_analyzer.analyze(path)
            except (SceneAnalysisError, OSError, ValueError):
                boundaries = []
                warnings.append(PlanningWarning(
                    code="scene_detection_unavailable",
                    message=f"Scene detection failed for {asset.original_filename}; the full clip will be treated as one scene.",
                ))
            storyboards.append(storyboard_generator.generate(
                asset.id,
                asset.original_filename,
                float(duration),
                boundaries,
            ))
        return storyboards, warnings

    def _analyze_motion(self, storage, assets, storyboards):
        """Collect bounded, local-only pixel-change evidence for video scenes."""
        by_id = {asset.id: asset for asset in assets}
        analyzer = LocalMotionAnalyzer(timeout_seconds=5, max_samples=180)
        measurements = {}
        warnings: list[PlanningWarning] = []
        video_storyboards = [
            storyboard for storyboard in storyboards
            if by_id.get(storyboard.asset_id) is not None
            and by_id[storyboard.asset_id].kind == MediaKind.VIDEO
        ]
        if len(video_storyboards) > 10:
            warnings.append(PlanningWarning(
                code="motion_asset_limit",
                message="Local visual-activity sampling was limited to the first 10 video assets to keep analysis bounded.",
            ))
            video_storyboards = video_storyboards[:10]
        for storyboard in video_storyboards:
            asset = by_id.get(storyboard.asset_id)
            if asset is None:
                continue
            try:
                path = storage.resolve(asset.storage_key)
                activity = analyzer.analyze(path, storyboard.scenes)
            except (MotionAnalysisError, OSError, ValueError):
                warnings.append(PlanningWarning(
                    code="local_motion_analysis_unavailable",
                    message=f"Local visual-activity sampling was unavailable for {storyboard.filename}; baseline pacing was retained.",
                ))
                continue
            for scene_index, measurement in activity.items():
                measurements[(asset.id, scene_index)] = {
                    "level": measurement.level,
                    "sample_count": measurement.sample_count,
                }
            if len(activity) < len(storyboard.scenes):
                warnings.append(PlanningWarning(
                    code="partial_local_motion_coverage",
                    message=f"Only {len(activity)} of {len(storyboard.scenes)} scenes in {storyboard.filename} had at least three usable one-second pixel-change samples; other scenes keep baseline pacing.",
                ))
        return measurements, warnings

    def _extract_balanced_frames(self, storage, assets, storyboards) -> list[KeyframeThumbnail]:
        by_id = {asset.id: asset for asset in assets}
        groups = [
            [(storyboard, scene) for scene in storyboard.scenes]
            for storyboard in storyboards
        ]
        selected = select_balanced_keyframes(
            groups,
            max_frames=self.MAX_ANALYSIS_FRAMES,
        )
        extractor = KeyframeExtractor(
            timeout_seconds=5,
            max_thumbnails=1,
            max_bytes_per_thumbnail=120_000,
            max_width=320,
        )
        results: list[KeyframeThumbnail] = []
        for storyboard, scene in selected:
            asset = by_id.get(storyboard.asset_id)
            if asset is None:
                continue
            try:
                path = storage.resolve(asset.storage_key)
                extracted = extractor.extract(path, [scene.keyframe_seconds])
            except Exception:
                continue
            if not extracted:
                continue
            frame_id = f"{asset.id}:{scene.keyframe_seconds:.3f}"
            results.append(replace(extracted[0], frame_id=frame_id))
        return results

    @staticmethod
    def build_timeline(
        *,
        project_id: UUID,
        assets: list[MediaAsset],
        intent: EditingIntent,
        creative: CreativeDecisionPlan,
        frame_rate: float,
        warnings: list[PlanningWarning] | None = None,
        assumptions: list[str] | None = None,
    ) -> EditingPlan:
        if (
            isinstance(frame_rate, bool)
            or not isinstance(frame_rate, (int, float))
            or not math.isfinite(frame_rate)
            or not 0 < frame_rate <= 240
        ):
            raise ValueError("Timeline frame rate must be finite and between 0 and 240 FPS.")

        assets_by_id = {
            asset.id: asset for asset in assets
            if asset.project_id == project_id
        }
        tracks_by_kind: dict[TrackKind, Track] = {}
        track_order = {
            TrackKind.VIDEO: 0,
            TrackKind.IMAGE: 1,
            TrackKind.AUDIO: 2,
        }
        transitions: list[TimelineTransition] = []
        previous_clip = None
        previous_track = None
        overlap_total = 0.0
        visual_count = 0

        for index, shot in enumerate(creative.decisions):
            asset = assets_by_id.get(shot.asset_id)
            if asset is None or asset.kind not in {MediaKind.VIDEO, MediaKind.IMAGE}:
                continue
            track_kind = TrackKind.VIDEO if asset.kind == MediaKind.VIDEO else TrackKind.IMAGE
            track = tracks_by_kind.get(track_kind)
            if track is None:
                track = Track(
                    name="AI Director — video" if track_kind == TrackKind.VIDEO else "AI Director — images",
                    kind=track_kind,
                    order=track_order[track_kind],
                )
                tracks_by_kind[track_kind] = track

            transition_duration = 0.0
            if index > 0 and previous_clip is not None and previous_track is track:
                suggestion_index = index - 1
                if suggestion_index < len(creative.transition_suggestions):
                    suggestion = creative.transition_suggestions[suggestion_index]
                    if suggestion.kind == "dissolve" and suggestion.duration_seconds > 0:
                        transition_duration = min(
                            suggestion.duration_seconds,
                            previous_clip.timeline_duration * 0.25,
                            shot.duration_seconds * 0.25,
                        )

            timeline_start = shot.timeline_start_seconds - overlap_total - transition_duration
            if timeline_start < -1e-6:
                transition_duration = 0.0
                timeline_start = shot.timeline_start_seconds - overlap_total
            timeline_start = max(0.0, timeline_start)

            source_in = 0.0 if asset.kind == MediaKind.IMAGE else shot.source_in_seconds
            source_out = (
                shot.duration_seconds
                if asset.kind == MediaKind.IMAGE
                else shot.source_out_seconds
            )
            if not math.isfinite(source_out) or source_out <= source_in:
                continue

            clip = Clip(
                asset_id=asset.id,
                timeline_start=timeline_start,
                source_in=source_in,
                source_out=source_out,
            )
            track.clips.append(clip)
            if transition_duration > 0 and previous_clip is not None and previous_track is track:
                transitions.append(TimelineTransition(
                    track_id=track.id,
                    from_clip_id=previous_clip.id,
                    to_clip_id=clip.id,
                    kind=TransitionKind.DISSOLVE,
                    duration_seconds=transition_duration,
                ))
                overlap_total += transition_duration
            previous_clip = clip
            previous_track = track
            visual_count += 1

        if visual_count == 0:
            raise ValueError("The Director could not select any valid visual shots.")

        timeline = Timeline(
            project_id=project_id,
            frame_rate=float(frame_rate),
            duration_seconds=max(
                clip.timeline_start + clip.timeline_duration
                for track in tracks_by_kind.values()
                for clip in track.clips
            ),
            tracks=list(tracks_by_kind.values()),
            transitions=transitions,
        )
        combined_warnings = list(warnings or [])
        combined_warnings.extend(creative.warnings)
        combined_assumptions = list(assumptions or [])
        if intent.include_music is not False:
            audio_assets = [
                asset for asset in assets_by_id.values()
                if asset.kind == MediaKind.AUDIO
            ]
            if audio_assets:
                selected_audio = audio_assets[0]
                duration = selected_audio.duration_seconds
                if (
                    duration is None
                    or not isinstance(duration, (int, float))
                    or isinstance(duration, bool)
                    or not math.isfinite(duration)
                    or duration <= 0
                ):
                    combined_warnings.append(PlanningWarning(
                        code="music_duration_unavailable",
                        message=f"Could not add {selected_audio.original_filename}: audio duration is unknown or invalid.",
                    ))
                else:
                    audio_duration = min(float(duration), timeline.duration_seconds)
                    fade = min(1.0, audio_duration / 2)
                    audio_track = Track(
                        name="AI Director — background audio",
                        kind=TrackKind.AUDIO,
                        order=track_order[TrackKind.AUDIO],
                        clips=[Clip(
                            asset_id=selected_audio.id,
                            timeline_start=0.0,
                            source_in=0.0,
                            source_out=audio_duration,
                            audio_volume=0.30,
                            audio_fade_in_seconds=fade,
                            audio_fade_out_seconds=fade,
                        )],
                    )
                    timeline.tracks.append(audio_track)
                    combined_assumptions.append(
                        f"Used the first supplied audio file ({selected_audio.original_filename}) as a background bed at 30% volume; its musical content was not classified."
                    )
                if len(audio_assets) > 1:
                    combined_warnings.append(PlanningWarning(
                        code="multiple_audio_assets",
                        message="More than one audio file is available; only the first was selected automatically.",
                    ))
            elif intent.include_music is True:
                combined_warnings.append(PlanningWarning(
                    code="music_unavailable",
                    message="Music was requested, but no audio file was supplied. Automatic free-music sourcing is not implemented yet.",
                ))
        if intent.include_captions is True:
            combined_warnings.append(PlanningWarning(
                code="transcript_required",
                message="Captions were requested, but speech transcription is not yet connected to the Director.",
            ))
        if intent.aspect_ratio:
            combined_warnings.append(PlanningWarning(
                code="aspect_ratio_not_applied",
                message=f"The requested {intent.aspect_ratio} aspect ratio is recorded but the current renderer profile is unchanged.",
            ))
        if intent.target_duration_seconds and timeline.duration_seconds + 1e-6 < intent.target_duration_seconds:
            combined_warnings.append(PlanningWarning(
                code="target_duration_unmet",
                message=f"Available analyzed scenes support {timeline.duration_seconds:.1f}s, shorter than the requested {intent.target_duration_seconds:.1f}s.",
            ))

        return EditingPlan(
            project_id=project_id,
            intent=intent,
            timeline=timeline,
            summary=(
                f"Director selected {visual_count} shot(s) from "
                f"{len({shot.asset_id for shot in creative.decisions})} source asset(s), "
                f"for a {timeline.duration_seconds:.1f}-second edit."
            ),
            assumptions=combined_assumptions,
            warnings=combined_warnings,
        )
