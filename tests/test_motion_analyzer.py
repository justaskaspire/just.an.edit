from pathlib import Path
import subprocess
from types import SimpleNamespace

from ai.motion_analyzer import LocalMotionAnalyzer
from ai.storyboard import StoryboardScene


def raw_frames(levels):
    frames = []
    for value in levels:
        frames.append(bytes([value]) * (64 * 36))
    return b"".join(frames)


def test_local_motion_analyzer_maps_low_pixel_change_to_scene(monkeypatch, tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"video")
    frames = raw_frames([10, 11, 12, 13, 14, 15])
    monkeypatch.setattr(
        "ai.motion_analyzer.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=frames),
    )
    scenes = [StoryboardScene(
        index=1, start_seconds=0, end_seconds=6, keyframe_seconds=3
    )]

    result = LocalMotionAnalyzer().analyze(source, scenes)

    assert result[1].level == "low"
    assert result[1].sample_count == 5
    assert result[1].mean_difference == 1.0


def test_local_motion_analyzer_keeps_short_scenes_unclassified(monkeypatch, tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"video")
    frames = raw_frames([0, 0, 0, 30])
    monkeypatch.setattr(
        "ai.motion_analyzer.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=frames),
    )
    scenes = [StoryboardScene(
        index=1, start_seconds=0, end_seconds=3, keyframe_seconds=1.5
    )]

    assert LocalMotionAnalyzer().analyze(source, scenes) == {}


def test_local_motion_analyzer_raises_on_timeout(monkeypatch, tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"video")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("ffmpeg", 8)

    monkeypatch.setattr("ai.motion_analyzer.subprocess.run", timeout)

    from ai.motion_analyzer import MotionAnalysisError
    import pytest

    with pytest.raises(MotionAnalysisError, match="time limit"):
        LocalMotionAnalyzer().analyze(
            source,
            [StoryboardScene(index=1, start_seconds=0, end_seconds=10, keyframe_seconds=5)],
        )


def test_local_motion_analyzer_rejects_symlink(tmp_path):
    from ai.motion_analyzer import MotionAnalysisError
    import pytest

    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    link = tmp_path / "link.mp4"
    link.symlink_to(source)

    with pytest.raises(MotionAnalysisError, match="missing or unsafe"):
        LocalMotionAnalyzer().analyze(
            link,
            [StoryboardScene(index=1, start_seconds=0, end_seconds=10, keyframe_seconds=5)],
        )


def test_motion_evidence_adjusts_pacing_only_with_minimum_sample_count():
    from uuid import uuid4

    from ai.creative_planner import CreativeDecisionPlanner
    from ai.models import EditingIntent, Pace
    from ai.storyboard import AssetStoryboard, StoryboardScene

    asset_id = uuid4()
    storyboard = AssetStoryboard(
        asset_id=asset_id,
        filename="active.mp4",
        duration_seconds=10.0,
        detected_boundaries=0,
        scenes=[StoryboardScene(
            index=1, start_seconds=0.0, end_seconds=10.0, keyframe_seconds=5.0
        )],
        note="Test storyboard.",
    )
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast edit", pace=Pace.FAST),
        motion_activity_by_scene={
            (asset_id, 1): {"level": "high", "sample_count": 3}
        },
    )

    assert len(plan.decisions) == 1
    assert plan.decisions[0].duration_seconds == 2.25
    assert plan.decisions[0].motion_activity_level == "high"
    assert plan.decisions[0].motion_sample_count == 3
    assert "weak pacing signal only" in plan.decisions[0].rationale
