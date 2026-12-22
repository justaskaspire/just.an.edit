"""Authenticated API endpoints used by the Telegram Mini App."""

import asyncio
from dataclasses import replace
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.miniapp_auth import require_miniapp_owner
from core.models import CaptionPosition, TrackKind, TransitionKind
from core.runtime import Runtime

router = APIRouter(prefix="/api/miniapp", tags=["miniapp"])


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class TrackCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: TrackKind


class ClipCreate(BaseModel):
    asset_id: UUID
    track_id: UUID
    timeline_start: float = Field(ge=0)
    source_in: float = Field(default=0, ge=0)
    source_out: float = Field(gt=0)
    playback_rate: float = Field(default=1.0, gt=0, le=16)


class ClipMove(BaseModel):
    timeline_start: float = Field(ge=0)


class ClipTrim(BaseModel):
    source_in: float = Field(ge=0)
    source_out: float = Field(gt=0)


class ClipSplit(BaseModel):
    timeline_position: float = Field(ge=0)


class ClipAudioUpdate(BaseModel):
    audio_volume: float | None = Field(default=None, ge=0, le=2)
    audio_muted: bool | None = None
    audio_fade_in_seconds: float | None = Field(default=None, ge=0, le=60)
    audio_fade_out_seconds: float | None = Field(default=None, ge=0, le=60)


class CaptionCreate(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    position: CaptionPosition = CaptionPosition.BOTTOM
    font_size: int = Field(default=28, ge=12, le=72)
    text_color: str = Field(default="#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    background_color: str | None = Field(default="#000000", pattern=r"^#[0-9A-Fa-f]{6}$")


class CaptionUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=500)
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, gt=0)
    position: CaptionPosition | None = None
    font_size: int | None = Field(default=None, ge=12, le=72)
    text_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    background_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")


class TransitionCreate(BaseModel):
    from_clip_id: UUID
    to_clip_id: UUID
    kind: Literal["dissolve"]
    duration_seconds: float = Field(gt=0, le=10)


def _runtime(request: Request) -> Runtime:
    return request.app.state.runtime


@router.get("/projects")
async def list_projects(request: Request, _: int = Depends(require_miniapp_owner)):
    runtime = _runtime(request)
    return [
        project.model_dump(mode="json")
        for project in runtime.project_manager.list_projects(include_archived=False)
    ]


@router.post("/projects", status_code=201)
async def create_project(
    payload: ProjectCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    try:
        project = runtime.project_manager.create_project(payload.title)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return project.model_dump(mode="json")


@router.get("/projects/{project_id}/timeline")
async def get_timeline(
    project_id: UUID,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    timeline = runtime.timeline_editor.get_timeline(project_id)
    media = runtime.database.list_media_assets(project_id)
    return {
        "timeline": timeline.model_dump(mode="json"),
        "media": [asset.model_dump(mode="json") for asset in media],
    }


@router.post("/projects/{project_id}/tracks", status_code=201)
async def create_track(
    project_id: UUID,
    payload: TrackCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        track = runtime.timeline_editor.create_track(project_id, payload.kind, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return track.model_dump(mode="json")


@router.post("/projects/{project_id}/clips", status_code=201)
async def create_clip(
    project_id: UUID,
    payload: ClipCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        clip = runtime.timeline_editor.add_clip(
            project_id,
            payload.asset_id,
            payload.track_id,
            timeline_start=payload.timeline_start,
            source_in=payload.source_in,
            source_out=payload.source_out,
            playback_rate=payload.playback_rate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return clip.model_dump(mode="json")


@router.patch("/projects/{project_id}/clips/{clip_id}/position")
async def move_clip(
    project_id: UUID,
    clip_id: UUID,
    payload: ClipMove,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        clip = runtime.timeline_editor.move_clip(project_id, clip_id, payload.timeline_start)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return clip.model_dump(mode="json")


@router.patch("/projects/{project_id}/clips/{clip_id}/trim")
async def trim_clip(
    project_id: UUID,
    clip_id: UUID,
    payload: ClipTrim,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        clip = runtime.timeline_editor.trim_clip(
            project_id, clip_id,
            source_in=payload.source_in,
            source_out=payload.source_out,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return clip.model_dump(mode="json")


@router.patch("/projects/{project_id}/clips/{clip_id}/audio")
async def update_clip_audio(
    project_id: UUID,
    clip_id: UUID,
    payload: ClipAudioUpdate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        clip = runtime.timeline_editor.set_clip_audio(
            project_id, clip_id, **payload.model_dump(exclude_unset=True, exclude_none=True)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return clip.model_dump(mode="json")


@router.post("/projects/{project_id}/captions", status_code=201)
async def create_caption(
    project_id: UUID,
    payload: CaptionCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        caption = runtime.timeline_editor.add_caption(
            project_id, **payload.model_dump(mode="python")
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return caption.model_dump(mode="json")


@router.patch("/projects/{project_id}/captions/{caption_id}")
async def update_caption(
    project_id: UUID,
    caption_id: UUID,
    payload: CaptionUpdate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        caption = runtime.timeline_editor.update_caption(
            project_id, caption_id,
            **payload.model_dump(mode="python", exclude_unset=True)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return caption.model_dump(mode="json")


@router.delete("/projects/{project_id}/captions/{caption_id}", status_code=204)
async def delete_caption(
    project_id: UUID,
    caption_id: UUID,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        runtime.timeline_editor.remove_caption(project_id, caption_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return None


@router.delete("/projects/{project_id}/clips/{clip_id}", status_code=204)
async def remove_clip(
    project_id: UUID,
    clip_id: UUID,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        runtime.timeline_editor.remove_clip(project_id, clip_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return None


@router.post("/projects/{project_id}/clips/{clip_id}/split", status_code=201)
async def split_clip(
    project_id: UUID,
    clip_id: UUID,
    payload: ClipSplit,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        left, right = runtime.timeline_editor.split_clip(
            project_id, clip_id, payload.timeline_position
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"left": left.model_dump(mode="json"), "right": right.model_dump(mode="json")}


@router.post("/projects/{project_id}/transitions", status_code=201)
async def create_transition(
    project_id: UUID,
    payload: TransitionCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        transition = runtime.timeline_editor.add_transition(
            project_id,
            payload.from_clip_id,
            payload.to_clip_id,
            kind=TransitionKind.DISSOLVE,
            duration_seconds=payload.duration_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return transition.model_dump(mode="json")


@router.delete("/projects/{project_id}/transitions/{transition_id}", status_code=204)
async def remove_transition(
    project_id: UUID,
    transition_id: UUID,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        runtime.timeline_editor.remove_transition(project_id, transition_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return None


class AIPlanRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)
    # Explicit per-request consent: storyboard thumbnails may be sent to OpenRouter.
    analyze_visuals: bool = False
    # Explicit consent to send the instruction and coarse technical metadata to a free text provider.
    use_ai: bool = False


@router.post("/projects/{project_id}/ai/plan")
async def preview_ai_plan(
    project_id: UUID,
    payload: AIPlanRequest,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    """Return an editable AI draft without saving it or starting a render."""
    from ai.instruction_interpreter import InstructionInterpreter
    from ai.editor_brain import AIEditingBrain
    from ai.media_analyzer import MediaAnalyzer
    from ai.timeline_generator import TimelineGenerator
    from ai.scene_analyzer import SceneAnalyzer, SceneAnalysisError
    from ai.motion_activity_analyzer import MotionActivityAnalyzer, MotionAnalysisError
    from ai.storyboard import StoryboardGenerator
    from ai.keyframe_extractor import KeyframeExtractor, KeyframeExtractionError
    from ai.frame_selection import select_balanced_keyframes
    from ai.providers.base import AIProviderError
    from ai.providers.openrouter_vision import OpenRouterVisionProvider
    from ai.visual_models import StoryboardVisualAnalysis
    from ai.creative_planner import CreativeDecisionPlanner
    from core.services.media_storage import MediaStorageError

    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    assets = runtime.database.list_media_assets(project_id)
    try:
        intent = InstructionInterpreter().interpret(payload.instruction)
        ai_provider_used = None
        ai_planning_warnings = []
        if payload.use_ai:
            # Consent covers instruction + coarse technical metadata only.
            # Filenames, media bytes, thumbnails, and frames are excluded.
            metadata = [
                {
                    "index": index + 1,
                    "kind": str(getattr(asset.kind, "value", asset.kind)),
                    "duration_seconds": asset.duration_seconds,
                    "width": asset.width,
                    "height": asset.height,
                    "has_audio": asset.has_audio,
                }
                for index, asset in enumerate(assets)
            ]
            try:
                intent, ai_provider_used = await AIEditingBrain().interpret(
                    settings=runtime.settings,
                    instruction=payload.instruction,
                    media_metadata=metadata,
                )
            except AIProviderError as exc:
                ai_planning_warnings.append(
                    f"AI interpretation unavailable; using the local rule-based interpretation. {str(exc)[:160]}"
                )
        analysis = MediaAnalyzer().analyze(assets)
        # Reading through the timeline editor creates an empty persisted timeline.
        # The preview must remain side-effect free, so read storage directly.
        existing = runtime.database.get_timeline(project_id)
        frame_rate = existing.frame_rate if existing is not None else 30.0
        plan = TimelineGenerator().generate(
            project_id, assets, intent, frame_rate=frame_rate,
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # Run deeper scene analysis only for a small number of real video files.
    # Missing files and FFmpeg failures become visible warnings, not API failures.
    storyboards = []
    storyboard_models = []
    motion_activity_by_scene = {}
    scene_warnings = []
    scene_analyzer = SceneAnalyzer(timeout_seconds=12, max_boundaries=40)
    storyboard_generator = StoryboardGenerator(max_scenes_per_asset=12)
    keyframe_extractor = KeyframeExtractor(timeout_seconds=4, max_thumbnails=6)
    analyzed_videos = 0
    vision_frame_groups = []
    for asset in assets:
        if getattr(asset.kind, "value", asset.kind) != "video" or not asset.duration_seconds:
            continue
        if analyzed_videos >= 2:
            scene_warnings.append(
                "Scene analysis is limited to the first two videos per preview."
            )
            break
        analyzed_videos += 1
        try:
            media_path = runtime.media_storage.resolve(asset.storage_key)
            if not media_path.is_file():
                scene_warnings.append(
                    f"Scene analysis skipped for {asset.original_filename}: stored media file is missing."
                )
                continue
            boundaries = await asyncio.to_thread(scene_analyzer.analyze, media_path)
            storyboard = storyboard_generator.generate(
                asset.id,
                asset.original_filename,
                asset.duration_seconds,
                boundaries,
            )
            storyboard_models.append(storyboard)
            storyboard_data = storyboard.model_dump(mode="json")
            try:
                motion_activity = await asyncio.to_thread(
                    MotionActivityAnalyzer().analyze_scenes,
                    media_path,
                    storyboard.scenes,
                )
                for scene, measurement in zip(storyboard.scenes, motion_activity):
                    motion_activity_by_scene[(asset.id, scene.index)] = measurement
                storyboard_data["motion_activity"] = [
                    {
                        "start_seconds": item.start_seconds,
                        "end_seconds": item.end_seconds,
                        "sample_count": item.sample_count,
                        "mean_activity": item.mean_activity,
                        "peak_activity": item.peak_activity,
                        "level": item.level,
                    }
                    for item in motion_activity
                ]
                if not motion_activity:
                    scene_warnings.append(
                        f"No usable local motion samples were available for {asset.original_filename}."
                    )
            except (MotionAnalysisError, OSError, ValueError) as exc:
                storyboard_data["motion_activity"] = []
                scene_warnings.append(
                    f"Local motion analysis unavailable for {asset.original_filename}: {str(exc)[:160]}"
                )
            keyframes = await asyncio.to_thread(
                keyframe_extractor.extract,
                media_path,
                [scene.keyframe_seconds for scene in storyboard.scenes],
            )
            # Asset UUID + source timestamp disambiguates identical timestamps across videos.
            keyframes = [
                replace(item, frame_id=f"{asset.id}:{item.timestamp_seconds:.3f}")
                for item in keyframes
            ]
            storyboard_data["keyframes"] = [
                {
                    "frame_id": item.frame_id,
                    "timestamp_seconds": item.timestamp_seconds,
                    "mime_type": item.mime_type,
                    "data_base64": item.data_base64,
                }
                for item in keyframes
            ]
            vision_frame_groups.append(keyframes)
            if not keyframes:
                scene_warnings.append(
                    f"No storyboard thumbnails could be extracted for {asset.original_filename}."
                )
            storyboards.append(storyboard_data)
        except (SceneAnalysisError, KeyframeExtractionError, MediaStorageError, OSError, ValueError) as exc:
            scene_warnings.append(
                f"Scene analysis unavailable for {asset.original_filename}: {str(exc)[:180]}"
            )

    # Share the provider's six-frame budget across analyzed videos instead of
    # letting the first video's thumbnails crowd later assets out.
    vision_frames = select_balanced_keyframes(vision_frame_groups, max_frames=6)

    visual_analysis = None
    visual_analysis_warnings = []
    if payload.analyze_visuals:
        api_key = runtime.settings.openrouter_api_key
        if runtime.settings.openrouter_paid_billing_enabled:
            visual_analysis_warnings.append(
                "Visual AI was not started because OpenRouter paid billing is marked enabled. No frames were sent."
            )
        elif not api_key:
            visual_analysis_warnings.append(
                "Visual AI was requested, but OPENROUTER_API_KEY is not configured. No frames were sent."
            )
        elif not vision_frames:
            visual_analysis_warnings.append(
                "Visual AI was requested, but no storyboard thumbnails were available. No frames were sent."
            )
        else:
            try:
                # One bounded request for the project; the provider itself enforces free-only routing.
                provider = OpenRouterVisionProvider(
                    api_key,
                    model=runtime.settings.openrouter_vision_model,
                )
                visual_analysis = await provider.analyze_frames(
                    instruction=payload.instruction,
                    frames=vision_frames[:6],
                    response_model=StoryboardVisualAnalysis,
                )
            except (AIProviderError, ValueError) as exc:
                visual_analysis_warnings.append(
                    f"Visual AI is unavailable: {str(exc)[:180]}"
                )

    # Analyze the selected music asset locally, and only when music was requested.
    # These are energy-transient candidates, not verified musical beats or BPM.
    audio_energy_markers = []
    audio_analysis_warnings = []
    if intent.include_music is True:
        from ai.audio_energy_analyzer import AudioEnergyAnalyzer, AudioAnalysisError
        audio_assets = [
            asset for asset in assets
            if getattr(asset.kind, "value", asset.kind) == "audio"
        ]
        if not audio_assets:
            audio_analysis_warnings.append(
                "Music-aware timing was requested, but the project has no stored audio asset."
            )
        else:
            try:
                audio_path = runtime.media_storage.resolve(audio_assets[0].storage_key)
                markers = await asyncio.to_thread(AudioEnergyAnalyzer().analyze, audio_path)
                audio_energy_markers = [
                    {"timestamp_seconds": item.timestamp_seconds, "strength": item.strength}
                    for item in markers
                ]
                if not audio_energy_markers:
                    audio_analysis_warnings.append(
                        "No clear audio-energy transients were detected; no beat positions were assumed."
                    )
            except (AudioAnalysisError, MediaStorageError, OSError, ValueError) as exc:
                audio_analysis_warnings.append(
                    f"Local audio-energy analysis unavailable: {str(exc)[:160]}"
                )

    creative_decisions = CreativeDecisionPlanner().plan(
        storyboard_models, intent, visual_analysis=visual_analysis,
        audio_energy_markers=audio_energy_markers,
        motion_activity_by_scene=motion_activity_by_scene,
    )

    return {
        "plan": plan.model_dump(mode="json"),
        "creative_decisions": creative_decisions.model_dump(mode="json"),
        "audio_energy_markers": audio_energy_markers,
        "audio_analysis_warnings": audio_analysis_warnings,
        "media_analysis": [item.model_dump(mode="json") for item in analysis],
        "storyboards": storyboards,
        "scene_analysis_warnings": scene_warnings,
        "visual_analysis": visual_analysis.model_dump(mode="json") if visual_analysis else None,
        "visual_analysis_requested": payload.analyze_visuals,
        "visual_analysis_warnings": visual_analysis_warnings,
        "ai_planning_requested": payload.use_ai,
        "ai_provider_used": ai_provider_used,
        "ai_planning_warnings": ai_planning_warnings,
        "saved": False,
        "render_started": False,
    }
