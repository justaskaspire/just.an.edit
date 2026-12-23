from uuid import uuid4

import pytest

from ai.creative_planner import (
    CreativeDecisionPlan,
    ShotDecision,
    TransitionSuggestion,
)
from ai.director import DirectorBrain
from ai.models import EditingIntent, Pace
from core.models import MediaAsset, MediaKind, TrackKind, TransitionKind


def make_asset(project_id, name, kind=MediaKind.VIDEO, duration=4.0):
    return MediaAsset(
        project_id=project_id,
        kind=kind,
        original_filename=name,
        storage_key=f"projects/{name}",
        size_bytes=10,
        duration_seconds=duration if kind != MediaKind.IMAGE else None,
    )


def make_shot(asset, *, scene=1, start=0.0, source_in=0.0, source_out=2.0):
    return ShotDecision(
        asset_id=asset.id,
        asset_name=asset.original_filename,
        scene_index=scene,
        source_in_seconds=source_in,
        source_out_seconds=source_out,
        timeline_start_seconds=start,
        duration_seconds=source_out - source_in,
        action="trim_to_pace",
        rationale="Test shot selection.",
    )


def make_creative(decisions, *, pace=Pace.NORMAL, transitions=None):
    duration = max(
        (item.timeline_start_seconds + item.duration_seconds for item in decisions),
        default=0.0,
    )
    return CreativeDecisionPlan(
        pace=pace,
        target_duration_seconds=None,
        estimated_duration_seconds=duration,
        decisions=decisions,
        transition_suggestions=transitions or [],
        audio_cut_suggestions=[],
        warnings=[],
        method_note="Test plan.",
    )


def test_director_builds_timeline_from_selected_source_ranges():
    project_id = uuid4()
    first = make_asset(project_id, "first.mp4")
    second = make_asset(project_id, "second.mp4")
    creative = make_creative([
        make_shot(first, start=0, source_in=0.5, source_out=2.0),
        make_shot(second, scene=2, start=1.5, source_in=1.0, source_out=3.0),
    ])
    intent = EditingIntent(original_instruction="Make a short edit", pace=Pace.FAST)

    plan = DirectorBrain.build_timeline(
        project_id=project_id,
        assets=[first, second],
        intent=intent,
        creative=creative,
        frame_rate=30,
    )

    video_tracks = [track for track in plan.timeline.tracks if track.kind == TrackKind.VIDEO]
    assert len(video_tracks) == 1
    assert len(video_tracks[0].clips) == 2
    assert video_tracks[0].clips[0].source_in == pytest.approx(0.5)
    assert video_tracks[0].clips[0].source_out == pytest.approx(2.0)
    assert video_tracks[0].clips[1].source_in == pytest.approx(1.0)
    assert video_tracks[0].clips[1].source_out == pytest.approx(3.0)
    assert video_tracks[0].clips[1].timeline_start == pytest.approx(1.5)


def test_director_applies_only_valid_overlapping_dissolve_suggestions():
    project_id = uuid4()
    first = make_asset(project_id, "first.mp4")
    second = make_asset(project_id, "second.mp4")
    decisions = [
        make_shot(first, start=0, source_in=0, source_out=2),
        make_shot(second, start=2, source_in=0, source_out=2),
    ]
    creative = make_creative(
        decisions,
        pace=Pace.SLOW,
        transitions=[TransitionSuggestion(
            from_asset_name="first.mp4",
            from_scene_index=1,
            to_asset_name="second.mp4",
            to_scene_index=1,
            kind="dissolve",
            duration_seconds=0.5,
            rationale="Slow-paced transition.",
            requires_overlap=True,
            renderer_supported=True,
        )],
    )

    plan = DirectorBrain.build_timeline(
        project_id=project_id,
        assets=[first, second],
        intent=EditingIntent(original_instruction="Make it slow", pace=Pace.SLOW),
        creative=creative,
        frame_rate=30,
    )

    assert len(plan.timeline.transitions) == 1
    transition = plan.timeline.transitions[0]
    assert transition.kind == TransitionKind.DISSOLVE
    clips = plan.timeline.tracks[0].clips
    assert clips[1].timeline_start == pytest.approx(1.5)
    overlap = (
        clips[0].timeline_start + clips[0].timeline_duration
        - clips[1].timeline_start
    )
    assert overlap == pytest.approx(transition.duration_seconds)
    assert plan.timeline.duration_seconds == pytest.approx(3.5)


def test_director_keeps_video_and_image_tracks_separate_without_overlaying_them():
    project_id = uuid4()
    video = make_asset(project_id, "video.mp4")
    image = make_asset(project_id, "still.jpg", MediaKind.IMAGE)
    creative = make_creative([
        make_shot(video, start=0, source_in=0, source_out=2),
        make_shot(image, start=2, source_in=0, source_out=3.5),
    ])
    plan = DirectorBrain.build_timeline(
        project_id=project_id,
        assets=[video, image],
        intent=EditingIntent(original_instruction="Make a video"),
        creative=creative,
        frame_rate=30,
    )

    assert [track.kind for track in plan.timeline.tracks] == [
        TrackKind.VIDEO, TrackKind.IMAGE
    ]
    assert plan.timeline.tracks[1].clips[0].timeline_start == pytest.approx(2)
    assert plan.timeline.tracks[1].clips[0].source_out == pytest.approx(3.5)


def test_director_uses_first_supplied_audio_as_a_low_volume_bed_by_default():
    project_id = uuid4()
    video = make_asset(project_id, "video.mp4", duration=5)
    music = make_asset(project_id, "music.mp3", MediaKind.AUDIO, duration=8)
    creative = make_creative([make_shot(video, start=0, source_in=0, source_out=3)])
    plan = DirectorBrain.build_timeline(
        project_id=project_id,
        assets=[video, music],
        intent=EditingIntent(original_instruction="Make a video"),
        creative=creative,
        frame_rate=30,
    )

    audio = next(track for track in plan.timeline.tracks if track.kind == TrackKind.AUDIO)
    clip = audio.clips[0]
    assert clip.source_out == pytest.approx(3)
    assert clip.audio_volume == pytest.approx(0.30)
    assert clip.audio_fade_in_seconds == pytest.approx(1.0)
    assert clip.audio_fade_out_seconds == pytest.approx(1.0)
    assert any("not classified" in item for item in plan.assumptions)


def test_director_respects_explicit_music_exclusion():
    project_id = uuid4()
    video = make_asset(project_id, "video.mp4")
    music = make_asset(project_id, "music.mp3", MediaKind.AUDIO)
    creative = make_creative([make_shot(video)])
    plan = DirectorBrain.build_timeline(
        project_id=project_id,
        assets=[video, music],
        intent=EditingIntent(
            original_instruction="Keep original audio only",
            include_music=False,
        ),
        creative=creative,
        frame_rate=30,
    )

    assert all(track.kind != TrackKind.AUDIO for track in plan.timeline.tracks)


def test_director_rejects_empty_or_invalid_shot_plan():
    project_id = uuid4()
    creative = make_creative([])
    with pytest.raises(ValueError, match="could not select"):
        DirectorBrain.build_timeline(
            project_id=project_id,
            assets=[],
            intent=EditingIntent(original_instruction="Make a video"),
            creative=creative,
            frame_rate=30,
        )


def test_director_orchestration_accepts_string_enum_values(monkeypatch):
    import asyncio

    import ai.director as director_module
    from ai.director import DirectorBrain
    from ai.models import EditingIntent
    from ai.storyboard import AssetStoryboard, StoryboardScene
    from core.config import Settings

    project_id = uuid4()
    video = make_asset(project_id, "source.mp4", duration=2.0)
    intent = EditingIntent(original_instruction="Make a short video")

    async def fake_interpret(self, **kwargs):
        return intent, "test-text-provider"

    monkeypatch.setattr(
        director_module.AIEditingBrain, "interpret", fake_interpret
    )
    storyboard = AssetStoryboard(
        asset_id=video.id,
        filename=video.original_filename,
        duration_seconds=2.0,
        detected_boundaries=0,
        scenes=[StoryboardScene(
            index=1,
            start_seconds=0.0,
            end_seconds=2.0,
            keyframe_seconds=1.0,
        )],
        note="Test storyboard.",
    )
    monkeypatch.setattr(
        DirectorBrain,
        "_build_storyboards",
        lambda self, storage, assets, project_id: ([storyboard], []),
    )
    monkeypatch.setattr(
        DirectorBrain,
        "_analyze_motion",
        lambda self, storage, assets, storyboards: ({}, []),
    )

    result = asyncio.run(DirectorBrain().direct(
        settings=Settings(),
        storage=object(),
        project_id=project_id,
        assets=[video],
        instruction="Make a short video",
        frame_rate=30,
    ))

    assert result.text_provider == "test-text-provider"
    assert len(result.plan.timeline.tracks[0].clips) == 1
    assert result.visual_provider is None
    assert result.visual_frame_count == 0
