from uuid import uuid4

import pytest

from ai.scene_analyzer import SceneBoundary
from ai.storyboard import StoryboardGenerator


def test_storyboard_uses_scene_boundaries_and_midpoint_keyframes():
    storyboard = StoryboardGenerator().generate(
        uuid4(),
        "clip.mp4",
        12,
        [SceneBoundary(3), SceneBoundary(8)],
    )
    assert [(s.start_seconds, s.end_seconds) for s in storyboard.scenes] == [
        (0, 3), (3, 8), (8, 12)
    ]
    assert [s.keyframe_seconds for s in storyboard.scenes] == [1.5, 5.5, 10]
    assert storyboard.detected_boundaries == 2


def test_storyboard_ignores_invalid_and_out_of_range_boundaries():
    storyboard = StoryboardGenerator().generate(
        uuid4(),
        "clip.mp4",
        10,
        [SceneBoundary(0), SceneBoundary(4), SceneBoundary(4), SceneBoundary(15)],
    )
    assert len(storyboard.scenes) == 2
    assert storyboard.detected_boundaries == 1


def test_storyboard_caps_scene_count():
    storyboard = StoryboardGenerator(max_scenes_per_asset=3).generate(
        uuid4(),
        "clip.mp4",
        10,
        [SceneBoundary(i) for i in range(1, 10)],
    )
    assert len(storyboard.scenes) == 3


def test_storyboard_rejects_invalid_duration_or_limit():
    with pytest.raises(ValueError):
        StoryboardGenerator(max_scenes_per_asset=0)
    with pytest.raises(ValueError):
        StoryboardGenerator().generate(uuid4(), "clip.mp4", 0, [])


def test_storyboard_rejects_non_finite_duration_and_ignores_bad_boundaries():
    with pytest.raises(ValueError, match="finite and positive"):
        StoryboardGenerator().generate(uuid4(), "clip.mp4", float("inf"), [])
    storyboard = StoryboardGenerator().generate(
        uuid4(), "clip.mp4", 10,
        [SceneBoundary(float("nan")), SceneBoundary(float("inf")), SceneBoundary(5)],
    )
    assert storyboard.detected_boundaries == 1
    assert len(storyboard.scenes) == 2


def test_storyboard_midpoint_calculation_stays_finite_for_large_duration():
    duration = 1.7e308
    storyboard = StoryboardGenerator().generate(
        uuid4(), "long.mp4", duration, []
    )
    assert len(storyboard.scenes) == 1
    assert storyboard.scenes[0].keyframe_seconds == duration / 2
