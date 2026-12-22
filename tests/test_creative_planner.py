from uuid import uuid4

from ai.creative_planner import CreativeDecisionPlanner
from ai.models import EditingIntent, Pace
from ai.scene_analyzer import SceneBoundary
from ai.storyboard import StoryboardGenerator
from ai.visual_models import StoryboardVisualAnalysis, VisualFrameAnalysis


def make_storyboard(duration=12, boundaries=(3, 8)):
    return StoryboardGenerator().generate(
        uuid4(),
        "clip.mp4",
        duration,
        [SceneBoundary(value) for value in boundaries],
    )


def test_fast_pace_trims_long_scenes_around_representative_keyframes():
    storyboard = make_storyboard()
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
    )

    assert len(plan.decisions) == 3
    assert [item.duration_seconds for item in plan.decisions] == [2.5, 2.5, 2.5]
    assert [item.action for item in plan.decisions] == ["trim_to_pace"] * 3
    for decision, scene in zip(plan.decisions, storyboard.scenes):
        assert scene.start_seconds <= decision.source_in_seconds
        assert decision.source_out_seconds <= scene.end_seconds
        assert decision.source_in_seconds <= scene.keyframe_seconds <= decision.source_out_seconds
    assert plan.estimated_duration_seconds == 7.5


def test_slow_pace_keeps_scenes_that_fit_the_six_second_guideline():
    storyboard = make_storyboard()
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make it calm", pace=Pace.SLOW),
    )

    assert [item.duration_seconds for item in plan.decisions] == [3, 5, 4]
    assert [item.action for item in plan.decisions] == ["keep_scene"] * 3


def test_target_duration_caps_last_shot_without_exceeding_request():
    storyboard = make_storyboard()
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(
            original_instruction="Make a 5 second video",
            pace=Pace.NORMAL,
            target_duration_seconds=5,
        ),
    )

    assert [item.duration_seconds for item in plan.decisions] == [3, 2]
    assert plan.estimated_duration_seconds == 5
    assert plan.warnings == []


def test_shortage_of_detected_scenes_is_reported():
    storyboard = make_storyboard(duration=3, boundaries=())
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(
            original_instruction="Make a 10 second video",
            target_duration_seconds=10,
        ),
    )

    assert plan.estimated_duration_seconds == 3
    assert any(item.code == "shot_target_unmet" for item in plan.warnings)


def test_visual_summary_and_opportunities_are_attached_as_context_only():
    storyboard = make_storyboard(duration=3, boundaries=())
    visual = StoryboardVisualAnalysis(
        frames=[VisualFrameAnalysis(
            frame_id="asset-a:1.500",
            timestamp_seconds=1.5,
            description="A person walking outdoors",
            confidence=0.7,
        )],
        overall_summary="Outdoor walking scene.",
        editing_opportunities=["Keep the walking movement continuous."],
    )
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a travel video"),
        visual_analysis=visual,
    )

    assert plan.visual_context == "Outdoor walking scene."
    assert plan.visual_opportunities == ["Keep the walking movement continuous."]
    assert "no story meaning" in plan.method_note


def test_empty_storyboards_return_a_warning_not_a_fake_decision():
    plan = CreativeDecisionPlanner().plan(
        [],
        EditingIntent(original_instruction="Make a video"),
    )

    assert plan.decisions == []
    assert plan.estimated_duration_seconds == 0
    assert any(item.code == "no_scene_decisions" for item in plan.warnings)


def test_shot_plan_is_bounded_to_24_decisions():
    storyboard = StoryboardGenerator(max_scenes_per_asset=30).generate(
        uuid4(),
        "long.mp4",
        30,
        [SceneBoundary(value) for value in range(1, 30)],
    )
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage"),
    )

    assert len(plan.decisions) == 24
    assert any(item.code == "shot_plan_limit" for item in plan.warnings)
