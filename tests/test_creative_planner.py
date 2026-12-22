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


def test_non_collection_audio_evidence_is_ignored_safely():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a music-synced montage"),
        audio_energy_markers=42,
    )

    assert plan.decisions
    assert plan.audio_cut_suggestions == []
    warning = next(
        item for item in plan.warnings
        if item.code == "invalid_audio_evidence_collection"
    )
    assert "all audio markers were ignored" in warning.message


def test_audio_evidence_with_ambiguous_truth_value_is_ignored_safely():
    class AmbiguousTruthValue:
        def __bool__(self):
            raise ValueError("truth value is ambiguous")

    storyboard = make_storyboard(duration=8, boundaries=(4,))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a music-synced montage"),
        audio_energy_markers=AmbiguousTruthValue(),
    )

    assert plan.decisions
    assert plan.audio_cut_suggestions == []
    assert any(
        warning.code == "invalid_audio_evidence_collection"
        for warning in plan.warnings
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


def test_visual_scores_reorder_shots_and_keep_asset_scene_mapping():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="A quiet establishing frame",
                confidence=0.9,
                story_relevance_score=0.2,
                visual_interest_score=0.3,
                suggested_role="development",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="A visually strong subject close-up",
                confidence=0.8,
                story_relevance_score=0.9,
                visual_interest_score=0.8,
                suggested_role="opening",
            ),
        ],
        overall_summary="Two scenes with different editorial relevance.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Open with the strongest visual"),
        visual_analysis=visual,
    )

    assert [item.scene_index for item in plan.decisions] == [second.index, first.index]
    assert [item.visual_score for item in plan.decisions] == [0.85, 0.25]
    assert plan.decisions[0].suggested_role == "opening"
    assert plan.decisions[1].suggested_role == "development"
    assert plan.decisions[0].asset_id == storyboard.asset_id
    assert plan.decisions[0].source_in_seconds <= second.keyframe_seconds <= plan.decisions[0].source_out_seconds


def test_unscored_scenes_keep_original_order_after_scored_scenes():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Strong frame",
                confidence=0.8,
                story_relevance_score=0.9,
            ),
        ],
        overall_summary="Only one frame received a score.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a video"),
        visual_analysis=visual,
    )

    assert [item.scene_index for item in plan.decisions] == [second.index, first.index]
    assert plan.decisions[0].visual_score == 0.9
    assert plan.decisions[1].visual_score is None


def test_role_aware_sequence_places_opening_before_ending_even_with_lower_score():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    opening, ending = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{opening.keyframe_seconds:.3f}",
                timestamp_seconds=opening.keyframe_seconds,
                description="Opening establishing frame",
                confidence=0.9,
                story_relevance_score=0.2,
                visual_interest_score=0.2,
                suggested_role="opening",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{ending.keyframe_seconds:.3f}",
                timestamp_seconds=ending.keyframe_seconds,
                description="Closing frame",
                confidence=0.9,
                story_relevance_score=1.0,
                visual_interest_score=1.0,
                suggested_role="ending",
            ),
        ],
        overall_summary="A possible opening and ending.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a beginning and ending"),
        visual_analysis=visual,
    )

    assert [item.scene_index for item in plan.decisions] == [opening.index, ending.index]
    assert [item.suggested_role for item in plan.decisions] == ["opening", "ending"]
    assert "verified continuity" in plan.method_note


def test_continuity_group_is_carried_to_matching_shot_only():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Person in a red jacket in a park",
                confidence=0.8,
                continuity_group="red-jacket-park",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Different indoor scene",
                confidence=0.8,
            ),
        ],
        overall_summary="Only the first frame has a tentative visual match label.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a sequence"),
        visual_analysis=visual,
    )

    by_scene = {item.scene_index: item for item in plan.decisions}
    assert by_scene[first.index].continuity_group == "red-jacket-park"
    assert by_scene[second.index].continuity_group is None


def test_transition_advice_is_conservative_for_normal_pace():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a montage", pace=Pace.NORMAL),
    )
    suggestion = plan.transition_suggestions[0]
    assert suggestion.kind == "cut"
    assert suggestion.duration_seconds == 0
    assert suggestion.requires_overlap is False
    assert "visual compatibility between these shots is unknown" in suggestion.rationale


def test_slow_pace_suggests_preview_only_dissolve_when_no_shared_visual_group():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a calm montage", pace=Pace.SLOW),
    )
    suggestion = plan.transition_suggestions[0]
    assert suggestion.kind == "dissolve"
    assert suggestion.duration_seconds == 0.5
    assert suggestion.requires_overlap is True
    assert "not a measured visual compatibility result" in suggestion.rationale


def test_same_tentative_visual_group_prefers_cut_even_at_slow_pace():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Person in a park",
                confidence=0.8,
                continuity_group="park-subject",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Same apparent person and setting",
                confidence=0.8,
                continuity_group="park-subject",
            ),
        ],
        overall_summary="Two frames with a tentative shared visual label.",
    )
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a calm sequence", pace=Pace.SLOW),
        visual_analysis=visual,
    )
    assert plan.transition_suggestions[0].kind == "cut"
    assert plan.transition_suggestions[0].requires_overlap is False



def test_visual_role_gaps_are_reported_without_inventing_opening_or_ending():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, _ = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[VisualFrameAnalysis(
            frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
            timestamp_seconds=first.keyframe_seconds,
            description="A frame without a clear narrative role",
            confidence=0.55,
            suggested_role="unspecified",
        )],
        overall_summary="Only one of two scenes was visually described.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a coherent story"),
        visual_analysis=visual,
    )

    codes = {warning.code for warning in plan.warnings}
    assert "partial_visual_coverage" in codes
    assert "limited_role_evidence" in codes
    assert "opening_role_unavailable" in codes
    assert "ending_role_unavailable" in codes
    assert [item.scene_index for item in plan.decisions] == [1, 2]


def test_missing_ending_role_is_reported_when_only_opening_and_development_exist():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Establishing frame",
                confidence=0.8,
                suggested_role="opening",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Developing frame",
                confidence=0.8,
                suggested_role="development",
            ),
        ],
        overall_summary="Opening and development suggestions only.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a story"),
        visual_analysis=visual,
    )

    codes = {warning.code for warning in plan.warnings}
    assert "ending_role_unavailable" in codes
    assert "opening_role_unavailable" not in codes



def test_identical_visual_descriptions_warn_about_possible_repetition_without_dropping_shots():
    storyboard = make_storyboard(duration=12, boundaries=(4, 8))
    frames = [
        VisualFrameAnalysis(
            frame_id=f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}",
            timestamp_seconds=scene.keyframe_seconds,
            description=description,
            confidence=0.8,
        )
        for scene, description in zip(
            storyboard.scenes,
            ["A person walking through a green park", "A person walking through a green park", "A person entering a building"],
        )
    ]
    visual = StoryboardVisualAnalysis(frames=frames, overall_summary="Three scene observations.")

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a varied montage"),
        visual_analysis=visual,
    )

    warning = next(item for item in plan.warnings if item.code == "repeated_visual_descriptions")
    assert "does not prove" in warning.message
    assert "no shots were removed" in warning.message
    assert len(plan.decisions) == 3


def test_distinct_visual_descriptions_do_not_trigger_repetition_warning():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}",
                timestamp_seconds=scene.keyframe_seconds,
                description=description,
                confidence=0.8,
            )
            for scene, description in zip(
                storyboard.scenes,
                ["A person walking outdoors", "A close-up of a meal being prepared"],
            )
        ],
        overall_summary="Two distinct scene observations.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a varied montage"),
        visual_analysis=visual,
    )

    assert not any(item.code == "repeated_visual_descriptions" for item in plan.warnings)



def test_diversity_score_compares_only_available_visual_descriptors_without_reordering():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="A person walking outdoors",
                confidence=0.9,
                visible_subjects=["person", "dog"],
                activity="walking",
                setting="park",
                composition="wide shot",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="A close-up of a meal indoors",
                confidence=0.9,
                visible_subjects=["chef"],
                activity="cooking",
                setting="kitchen",
                composition="close-up",
            ),
        ],
        overall_summary="Two frames with different descriptive labels.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a varied montage"),
        visual_analysis=visual,
    )

    assert [item.scene_index for item in plan.decisions] == [1, 2]
    assert plan.decisions[0].diversity_score is None
    assert plan.decisions[1].diversity_score == 1.0
    assert "not quality scores" in plan.method_note


def test_diversity_score_is_zero_when_adjacent_frames_share_all_available_labels():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    first, second = storyboard.scenes
    frames = [
        VisualFrameAnalysis(
            frame_id=f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}",
            timestamp_seconds=scene.keyframe_seconds,
            description=f"Frame {index}",
            confidence=0.9,
            visible_subjects=["person", " bicycle "],
            activity="riding",
            setting="street",
            composition="wide shot",
        )
        for index, scene in enumerate((first, second))
    ]
    visual = StoryboardVisualAnalysis(
        frames=frames,
        overall_summary="The same descriptive labels appear in both frames.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a montage"),
        visual_analysis=visual,
    )

    assert plan.decisions[1].diversity_score == 0.0


def test_role_aware_pacing_varies_shot_lengths_within_requested_pace():
    storyboard = make_storyboard(duration=12, boundaries=(4, 8))
    scenes = storyboard.scenes
    roles = ["opening", "transition", "ending"]
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}",
                timestamp_seconds=scene.keyframe_seconds,
                description=f"Frame with {role} role",
                confidence=0.9,
                suggested_role=role,
            )
            for scene, role in zip(scenes, roles)
        ],
        overall_summary="Three tentative editorial roles.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        visual_analysis=visual,
    )

    assert [item.suggested_role for item in plan.decisions] == roles
    assert [item.duration_seconds for item in plan.decisions] == [2.875, 2.125, 2.875]
    assert all(item.duration_seconds <= 2.875 for item in plan.decisions)
    assert "not motion-aware timing" in plan.method_note
    assert all("role guideline" in item.rationale for item in plan.decisions)


def test_role_aware_pacing_does_not_change_base_timing_without_visual_roles():
    storyboard = make_storyboard(duration=12, boundaries=(4, 8))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
    )

    assert [item.duration_seconds for item in plan.decisions] == [2.5, 2.5, 2.5]



def test_audio_energy_candidate_suggests_nearby_cut_without_changing_shot_timing():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a montage", pace=Pace.NORMAL),
        audio_energy_markers=[
            {"timestamp_seconds": 4.12, "strength": 0.42},
            {"timestamp_seconds": 7.0, "strength": 0.8},
        ],
    )

    assert len(plan.audio_cut_suggestions) == 1
    suggestion = plan.audio_cut_suggestions[0]
    assert suggestion.after_shot_index == 1
    assert suggestion.current_cut_seconds == 4
    assert suggestion.suggested_cut_seconds == 4.12
    assert suggestion.offset_seconds == 0.12
    assert "not a confirmed beat" in suggestion.rationale
    assert [item.timeline_start_seconds for item in plan.decisions] == [0, 4]
    assert [item.duration_seconds for item in plan.decisions] == [4, 4]


def test_weak_audio_alignment_keeps_original_pace_timing_and_warns():
    storyboard = make_storyboard(duration=8, boundaries=(4,))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a montage", pace=Pace.NORMAL),
        audio_energy_markers=[{"timestamp_seconds": 6.0, "strength": 0.5}],
    )

    assert plan.audio_cut_suggestions == []
    assert any(item.code == "audio_alignment_evidence_weak" for item in plan.warnings)
    assert [item.timeline_start_seconds for item in plan.decisions] == [0, 4]


def test_audio_alignment_ignores_invalid_markers_and_never_reuses_one_marker():
    storyboard = make_storyboard(duration=12, boundaries=(4, 8))
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a montage", pace=Pace.NORMAL),
        audio_energy_markers=[
            {"timestamp_seconds": float("nan"), "strength": 0.8},
            {"timestamp_seconds": True, "strength": 0.9},
            {"timestamp_seconds": 4.12, "strength": True},
            {"timestamp_seconds": 4.1, "strength": 0.5},
        ],
    )

    assert len(plan.audio_cut_suggestions) == 1
    assert plan.audio_cut_suggestions[0].after_shot_index == 1
    assert any(item.code == "partial_audio_alignment" for item in plan.warnings)




def test_out_of_range_motion_samples_cannot_win_visual_score_tie_break():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="First scene",
                confidence=0.9,
                story_relevance_score=0.8,
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Second scene",
                confidence=0.9,
                story_relevance_score=0.8,
            ),
        ],
        overall_summary="Two equally scored scenes.",
    )
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a montage"),
        visual_analysis=visual,
        motion_activity_by_scene={
            (storyboard.asset_id, first.index): {"level": "low", "sample_count": 5},
            (storyboard.asset_id, second.index): {"level": "high", "sample_count": 1201},
        },
    )

    assert [shot.scene_index for shot in plan.decisions] == [first.index, second.index]
    assert plan.decisions[1].motion_activity_level is None
    assert plan.decisions[1].motion_sample_count is None


def test_local_motion_evidence_applies_only_a_small_explicit_pacing_adjustment():
    storyboard = make_storyboard(duration=12, boundaries=(3, 8))
    baseline = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
    )
    motion = {
        (storyboard.asset_id, scene.index): {
            "level": "high",
            "sample_count": 8,
        }
        for scene in storyboard.scenes
    }
    adjusted = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        motion_activity_by_scene=motion,
    )

    assert [shot.duration_seconds for shot in baseline.decisions] == [2.5, 2.5, 2.5]
    assert [shot.duration_seconds for shot in adjusted.decisions] == [2.25, 2.25, 2.25]
    assert [shot.motion_activity_level for shot in adjusted.decisions] == ["high"] * 3
    assert [shot.motion_sample_count for shot in adjusted.decisions] == [8] * 3
    assert all("weak pacing signal only" in shot.rationale for shot in adjusted.decisions)
    assert "not action recognition" in adjusted.method_note





def test_non_mapping_motion_evidence_is_ignored_safely():
    storyboard = make_storyboard(duration=6, boundaries=())
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        motion_activity_by_scene=[{"level": "high", "sample_count": 10}],
    )
    assert len(plan.decisions) == 1
    assert plan.decisions[0].motion_activity_level is None
    assert plan.decisions[0].motion_sample_count is None
    assert any(
        warning.code == "invalid_motion_evidence_map"
        for warning in plan.warnings
    )


def test_unhashable_motion_levels_are_ignored_safely():
    storyboard = make_storyboard(duration=6, boundaries=())
    scene = storyboard.scenes[0]
    for invalid_level in (["high"], {"level": "high"}):
        plan = CreativeDecisionPlanner().plan(
            [storyboard],
            EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
            motion_activity_by_scene={
                (storyboard.asset_id, scene.index): {
                    "level": invalid_level,
                    "sample_count": 8,
                }
            },
        )
        assert plan.decisions[0].motion_activity_level is None
        assert plan.decisions[0].motion_sample_count is None
        assert any(
            warning.code == "insufficient_motion_evidence"
            for warning in plan.warnings
        )


def test_motion_sample_count_above_analyzer_limit_is_ignored_safely():
    storyboard = make_storyboard(duration=6, boundaries=())
    scene = storyboard.scenes[0]
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        motion_activity_by_scene={
            (storyboard.asset_id, scene.index): {
                "level": "high",
                "sample_count": 1201,
            }
        },
    )

    assert plan.decisions[0].motion_activity_level is None
    assert plan.decisions[0].motion_sample_count is None
    assert any(
        warning.code == "insufficient_motion_evidence"
        for warning in plan.warnings
    )


def test_low_motion_evidence_slightly_lengthens_pacing_without_exceeding_scene_bounds():
    storyboard = make_storyboard(duration=12, boundaries=(3, 8))
    motion = {
        (storyboard.asset_id, scene.index): {
            "level": "low",
            "sample_count": 5,
        }
        for scene in storyboard.scenes
    }
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        motion_activity_by_scene=motion,
    )

    assert [shot.duration_seconds for shot in plan.decisions] == [2.625, 2.625, 2.625]
    for shot, scene in zip(plan.decisions, storyboard.scenes):
        assert scene.start_seconds <= shot.source_in_seconds
        assert shot.source_out_seconds <= scene.end_seconds


def test_sparse_motion_samples_do_not_change_baseline_pacing():
    storyboard = make_storyboard(duration=12, boundaries=(3, 8))
    motion = {
        (storyboard.asset_id, scene.index): {
            "level": "high",
            "sample_count": 2,
        }
        for scene in storyboard.scenes
    }
    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        motion_activity_by_scene=motion,
    )

    assert [shot.duration_seconds for shot in plan.decisions] == [2.5, 2.5, 2.5]
    assert all(shot.motion_activity_level is None for shot in plan.decisions)
    assert any(warning.code == "insufficient_motion_evidence" for warning in plan.warnings)


def test_no_motion_signal_preserves_existing_decisions():
    storyboard = make_storyboard(duration=12, boundaries=(3, 8))
    intent = EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST)
    without_signal = CreativeDecisionPlanner().plan([storyboard], intent)
    with_empty_signal = CreativeDecisionPlanner().plan(
        [storyboard], intent, motion_activity_by_scene={}
    )

    assert [shot.model_dump() for shot in without_signal.decisions] == [
        shot.model_dump() for shot in with_empty_signal.decisions
    ]
    assert without_signal.estimated_duration_seconds == with_empty_signal.estimated_duration_seconds



def test_motion_breaks_only_equal_visual_score_ties_within_same_role():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="First scene",
                confidence=0.9,
                story_relevance_score=0.8,
                visual_interest_score=0.8,
                suggested_role="development",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Second scene",
                confidence=0.9,
                story_relevance_score=0.8,
                visual_interest_score=0.8,
                suggested_role="development",
            ),
        ],
        overall_summary="Two equally scored development scenes.",
    )
    motion = {
        (storyboard.asset_id, first.index): {"level": "low", "sample_count": 6},
        (storyboard.asset_id, second.index): {"level": "high", "sample_count": 6},
    }

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a dynamic sequence"),
        visual_analysis=visual,
        motion_activity_by_scene=motion,
    )

    assert [shot.scene_index for shot in plan.decisions] == [second.index, first.index]
    assert [shot.visual_score for shot in plan.decisions] == [0.8, 0.8]
    rationale = plan.decisions[0].rationale
    assert "Activity only breaks equal visual-score ties." in rationale
    assert "weak pacing signal only" in rationale
    assert len(rationale) <= 240


def test_visual_score_remains_primary_over_motion_tie_break_signal():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="First scene",
                confidence=0.9,
                story_relevance_score=0.9,
                visual_interest_score=0.9,
                suggested_role="development",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Second scene",
                confidence=0.9,
                story_relevance_score=0.3,
                visual_interest_score=0.3,
                suggested_role="development",
            ),
        ],
        overall_summary="The first scene has the stronger visual score.",
    )
    motion = {
        (storyboard.asset_id, first.index): {"level": "low", "sample_count": 6},
        (storyboard.asset_id, second.index): {"level": "high", "sample_count": 6},
    }

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a dynamic sequence"),
        visual_analysis=visual,
        motion_activity_by_scene=motion,
    )

    assert [shot.scene_index for shot in plan.decisions] == [first.index, second.index]
    assert [shot.visual_score for shot in plan.decisions] == [0.9, 0.3]


def test_sparse_motion_does_not_break_equal_visual_score_ties():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="First scene",
                confidence=0.9,
                story_relevance_score=0.8,
                visual_interest_score=0.8,
                suggested_role="development",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Second scene",
                confidence=0.9,
                story_relevance_score=0.8,
                visual_interest_score=0.8,
                suggested_role="development",
            ),
        ],
        overall_summary="Two equally scored development scenes.",
    )
    motion = {
        (storyboard.asset_id, first.index): {"level": "low", "sample_count": 6},
        (storyboard.asset_id, second.index): {"level": "high", "sample_count": 2},
    }

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a dynamic sequence"),
        visual_analysis=visual,
        motion_activity_by_scene=motion,
    )

    assert [shot.scene_index for shot in plan.decisions] == [first.index, second.index]

def test_matching_continuity_labels_across_different_assets_do_not_imply_continuity():
    first_storyboard = make_storyboard(duration=4, boundaries=())
    second_storyboard = make_storyboard(duration=4, boundaries=())
    first_scene = first_storyboard.scenes[0]
    second_scene = second_storyboard.scenes[0]
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{first_storyboard.asset_id}:{first_scene.keyframe_seconds:.3f}",
                timestamp_seconds=first_scene.keyframe_seconds,
                description="Person standing near a building",
                confidence=0.9,
                continuity_group="same-label",
            ),
            VisualFrameAnalysis(
                frame_id=f"{second_storyboard.asset_id}:{second_scene.keyframe_seconds:.3f}",
                timestamp_seconds=second_scene.keyframe_seconds,
                description="Person standing near a lake",
                confidence=0.9,
                continuity_group="same-label",
            ),
        ],
        overall_summary="Two separate source videos reuse the same model label.",
    )

    plan = CreativeDecisionPlanner().plan(
        [first_storyboard, second_storyboard],
        EditingIntent(original_instruction="Make a calm sequence", pace=Pace.SLOW),
        visual_analysis=visual,
    )

    assert len(plan.decisions) == 2
    assert plan.decisions[0].asset_id != plan.decisions[1].asset_id
    assert plan.transition_suggestions[0].kind == "dissolve"
    assert plan.transition_suggestions[0].requires_overlap is True
    assert "visual compatibility" in plan.transition_suggestions[0].rationale


def test_shot_rationale_is_never_silently_truncated():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="First scene",
                confidence=0.9,
                story_relevance_score=0.8,
                visual_interest_score=0.8,
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Second scene",
                confidence=0.9,
                story_relevance_score=0.8,
                visual_interest_score=0.8,
            ),
        ],
        overall_summary="Two scored scenes.",
    )
    motion = {
        (storyboard.asset_id, first.index): {"level": "high", "sample_count": 1200},
        (storyboard.asset_id, second.index): {"level": "high", "sample_count": 1200},
    }

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a fast montage", pace=Pace.FAST),
        visual_analysis=visual,
        motion_activity_by_scene=motion,
    )

    for shot in plan.decisions:
        assert len(shot.rationale) <= 240
        assert "weak pacing signal only" in shot.rationale
        assert "Activity only breaks equal visual-score ties." in shot.rationale



def test_low_confidence_visual_frame_is_excluded_from_editorial_decisions():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Uncertain ending suggestion",
                confidence=0.3,
                story_relevance_score=1.0,
                visual_interest_score=1.0,
                suggested_role="ending",
                continuity_group="uncertain-group",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Higher confidence opening suggestion",
                confidence=0.9,
                story_relevance_score=0.6,
                visual_interest_score=0.6,
                suggested_role="opening",
            ),
        ],
        overall_summary="One low-confidence and one higher-confidence observation.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a story sequence"),
        visual_analysis=visual,
    )

    assert [shot.scene_index for shot in plan.decisions] == [second.index, first.index]
    assert plan.decisions[0].suggested_role == "opening"
    assert plan.decisions[1].suggested_role == "unspecified"
    assert plan.decisions[1].visual_score is None
    assert plan.decisions[1].continuity_group is None
    assert any(w.code == "low_confidence_visual_evidence" for w in plan.warnings)


def test_conflicting_visual_score_dimensions_are_withheld_not_averaged():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Conflicting score evidence",
                confidence=0.9,
                story_relevance_score=0.1,
                visual_interest_score=0.9,
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Consistent score evidence",
                confidence=0.9,
                story_relevance_score=0.6,
                visual_interest_score=0.6,
            ),
        ],
        overall_summary="The first frame has conflicting score dimensions.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Select the strongest moments"),
        visual_analysis=visual,
    )

    assert [shot.scene_index for shot in plan.decisions] == [second.index, first.index]
    assert plan.decisions[0].visual_score == 0.6
    assert plan.decisions[1].visual_score is None
    assert any(w.code == "conflicting_visual_scores" for w in plan.warnings)


def test_varying_observations_in_tentative_continuity_group_are_flagged():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Person walking outdoors",
                confidence=0.9,
                activity="walking",
                setting="outdoor street",
                continuity_group="sequence-a",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Person sitting indoors",
                confidence=0.9,
                activity="sitting",
                setting="indoor room",
                continuity_group="sequence-a",
            ),
        ],
        overall_summary="Two observations share a tentative continuity label.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make a calm sequence"),
        visual_analysis=visual,
    )

    warning = next(
        item for item in plan.warnings
        if item.code == "continuity_observation_variance"
    )
    assert "real scene changes" in warning.message
    assert len(plan.decisions) == 2
    # The warning is informational: it does not delete or reorder scenes.
    assert [item.scene_index for item in plan.decisions] == [first.index, second.index]


def test_different_visible_subject_labels_within_continuity_group_are_flagged():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="A person beside a car",
                confidence=0.9,
                visible_subjects=["person", "car"],
                continuity_group="sequence-subjects",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="A dog near a bicycle",
                confidence=0.9,
                visible_subjects=["dog", "bicycle"],
                continuity_group="sequence-subjects",
            ),
        ],
        overall_summary="Visible-subject labels differ across two frames.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Keep the sequence coherent"),
        visual_analysis=visual,
    )

    warning = next(
        item for item in plan.warnings
        if item.code == "continuity_subject_variance"
    )
    assert "not proof of an identity change" in warning.message
    assert len(plan.decisions) == 2
    assert [item.scene_index for item in plan.decisions] == [first.index, second.index]


def test_overlapping_visible_subject_labels_do_not_trigger_subject_variance_warning():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds,
                description="Person standing",
                confidence=0.9,
                visible_subjects=["Person", "red car"],
                continuity_group="sequence-shared",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds,
                description="Person walking",
                confidence=0.9,
                visible_subjects=[" person ", "street"],
                continuity_group="sequence-shared",
            ),
        ],
        overall_summary="The subject label overlaps after normalization.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Keep the sequence coherent"),
        visual_analysis=visual,
    )

    assert not any(
        item.code == "continuity_subject_variance"
        for item in plan.warnings
    )


def test_same_continuity_label_in_different_assets_is_never_compared():
    # One scene per asset isolates the cross-asset label-scope behavior.
    first_asset = make_storyboard(duration=6, boundaries=())
    second_asset = make_storyboard(duration=6, boundaries=())
    first_scene = first_asset.scenes[0]
    second_scene = second_asset.scenes[0]
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{first_asset.asset_id}:{first_scene.keyframe_seconds:.3f}",
                timestamp_seconds=first_scene.keyframe_seconds,
                description="Person beside a car",
                confidence=0.9,
                visible_subjects=["person", "car"],
                activity="standing",
                setting="parking lot",
                continuity_group="same-label",
            ),
            VisualFrameAnalysis(
                frame_id=f"{second_asset.asset_id}:{second_scene.keyframe_seconds:.3f}",
                timestamp_seconds=second_scene.keyframe_seconds,
                description="Dog beside a bicycle",
                confidence=0.9,
                visible_subjects=["dog", "bicycle"],
                activity="running",
                setting="park",
                continuity_group="same-label",
            ),
        ],
        overall_summary="Two different assets happen to reuse a group label.",
    )

    plan = CreativeDecisionPlanner().plan(
        [first_asset, second_asset],
        EditingIntent(original_instruction="Create a sequence"),
        visual_analysis=visual,
    )

    assert not any(
        item.code in {
            "continuity_subject_variance",
            "continuity_observation_variance",
        }
        for item in plan.warnings
    )
    assert len(plan.decisions) == 2


def test_unknown_visual_frame_reference_is_ignored_with_warning():
    storyboard = make_storyboard(duration=6, boundaries=())
    scene = storyboard.scenes[0]
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id="not-a-frame-from-this-preview",
                timestamp_seconds=scene.keyframe_seconds,
                description="Unmatched model output",
                confidence=0.99,
                story_relevance_score=1.0,
                suggested_role="opening",
            ),
        ],
        overall_summary="Contains an unknown frame reference.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Make an opening"),
        visual_analysis=visual,
    )

    assert plan.decisions[0].suggested_role == "unspecified"
    warning = next(
        item for item in plan.warnings
        if item.code == "unknown_visual_frame_reference"
    )
    assert "ignored" in warning.message


def test_duplicate_visual_frame_references_are_all_ignored_as_ambiguous():
    storyboard = make_storyboard(duration=6, boundaries=())
    scene = storyboard.scenes[0]
    frame_id = f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}"
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=frame_id,
                timestamp_seconds=scene.keyframe_seconds,
                description="First conflicting response",
                confidence=0.99,
                story_relevance_score=1.0,
                suggested_role="opening",
            ),
            VisualFrameAnalysis(
                frame_id=frame_id,
                timestamp_seconds=scene.keyframe_seconds,
                description="Second conflicting response",
                confidence=0.99,
                story_relevance_score=0.0,
                suggested_role="ending",
            ),
        ],
        overall_summary="Contains duplicate frame references.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a sequence"),
        visual_analysis=visual,
    )

    assert plan.decisions[0].suggested_role == "unspecified"
    assert plan.decisions[0].visual_score is None
    warning = next(
        item for item in plan.warnings
        if item.code == "duplicate_visual_frame_reference"
    )
    assert "ignored as ambiguous" in warning.message


def test_visual_frame_timestamp_mismatch_is_ignored_even_when_id_matches():
    storyboard = make_storyboard(duration=6, boundaries=())
    scene = storyboard.scenes[0]
    frame_id = f"{storyboard.asset_id}:{scene.keyframe_seconds:.3f}"
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=frame_id,
                timestamp_seconds=scene.keyframe_seconds + 0.2,
                description="Timestamp does not match the referenced frame",
                confidence=0.99,
                story_relevance_score=1.0,
                suggested_role="opening",
            ),
        ],
        overall_summary="Contains a mismatched frame timestamp.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create an opening"),
        visual_analysis=visual,
    )

    assert plan.decisions[0].suggested_role == "unspecified"
    assert plan.decisions[0].visual_score is None
    warning = next(
        item for item in plan.warnings
        if item.code == "visual_frame_timestamp_mismatch"
    )
    assert "ignored" in warning.message


def test_visual_timestamp_tolerance_accepts_near_match_and_rejects_outside_boundary():
    storyboard = make_storyboard(duration=12, boundaries=(6,))
    first, second = storyboard.scenes
    visual = StoryboardVisualAnalysis(
        frames=[
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{first.keyframe_seconds:.3f}",
                timestamp_seconds=first.keyframe_seconds + 0.049,
                description="Within timestamp tolerance",
                confidence=0.99,
                suggested_role="opening",
            ),
            VisualFrameAnalysis(
                frame_id=f"{storyboard.asset_id}:{second.keyframe_seconds:.3f}",
                timestamp_seconds=second.keyframe_seconds + 0.051,
                description="Outside timestamp tolerance",
                confidence=0.99,
                suggested_role="ending",
            ),
        ],
        overall_summary="One timestamp is within tolerance and one is outside it.",
    )

    plan = CreativeDecisionPlanner().plan(
        [storyboard],
        EditingIntent(original_instruction="Create a story sequence"),
        visual_analysis=visual,
    )

    decisions_by_scene = {item.scene_index: item for item in plan.decisions}
    assert decisions_by_scene[first.index].suggested_role == "opening"
    assert decisions_by_scene[second.index].suggested_role == "unspecified"
    assert any(
        warning.code == "visual_frame_timestamp_mismatch"
        for warning in plan.warnings
    )
