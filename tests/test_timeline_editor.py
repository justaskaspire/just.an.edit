from uuid import uuid4

import pytest

from core.database import Database
from core.models import (
    MediaAsset,
    MediaKind,
    Project,
    Timeline,
    TimelineTransition,
    TrackKind,
    TransitionKind,
)
from core.services.project_manager import ProjectManager
from core.services.timeline_editor import TimelineEditError, TimelineEditor


@pytest.fixture
def workspace(tmp_path):
    database = Database(tmp_path / "timeline.sqlite3")
    database.initialize()
    manager = ProjectManager(database)
    project = manager.create_project("Timeline test")
    editor = TimelineEditor(database)
    video = MediaAsset(
        project_id=project.id,
        kind=MediaKind.VIDEO,
        original_filename="clip.mp4",
        storage_key="projects/test/clip.mp4",
        size_bytes=100,
        duration_seconds=12,
    )
    image = MediaAsset(
        project_id=project.id,
        kind=MediaKind.IMAGE,
        original_filename="still.jpg",
        storage_key="projects/test/still.jpg",
        size_bytes=50,
    )
    database.save_media_asset(video)
    database.save_media_asset(image)
    yield database, manager, editor, project, video, image
    database.close()


def test_create_track_and_add_clip_are_saved_as_revision(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main video")
    clip = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=1.011, source_in=0.011, source_out=5.011,
    )

    timeline = database.get_timeline(project.id)
    assert timeline is not None
    assert timeline.tracks[0].clips[0].id == clip.id
    assert clip.timeline_start == pytest.approx(1.0)
    assert clip.source_in == pytest.approx(0.0)
    assert clip.source_out == pytest.approx(5.0)
    assert timeline.duration_seconds == pytest.approx(6.0)
    assert database.list_revisions(project.id)[-1].note == "Added clip from clip.mp4"


def test_add_clip_rejects_foreign_asset_and_wrong_track_kind(workspace):
    database, _, editor, project, video, _ = workspace
    image_track = editor.create_track(project.id, TrackKind.IMAGE, "Images")
    with pytest.raises(TimelineEditError, match="must be placed"):
        editor.add_clip(
            project.id, video.id, image_track.id,
            timeline_start=0, source_in=0, source_out=2,
        )
    other_project = Project(title="Other")
    database.save_project(other_project)
    foreign_asset = MediaAsset(
        project_id=other_project.id,
        kind=MediaKind.VIDEO,
        original_filename="foreign.mp4",
        storage_key="foreign.mp4",
        size_bytes=1,
        duration_seconds=3,
    )
    database.save_media_asset(foreign_asset)
    with pytest.raises(TimelineEditError, match="does not belong"):
        editor.add_clip(
            project.id, foreign_asset.id, image_track.id,
            timeline_start=0, source_in=0, source_out=2,
        )


def test_move_trim_and_remove_clip_update_timeline(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    clip = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=8,
    )
    moved = editor.move_clip(project.id, clip.id, 4.02)
    assert moved.timeline_start == pytest.approx(121 / 30)
    trimmed = editor.trim_clip(
        project.id, clip.id, source_in=1.02, source_out=6.02,
    )
    assert trimmed.source_in == pytest.approx(31 / 30)
    assert trimmed.source_out == pytest.approx(181 / 30)
    assert database.get_timeline(project.id).duration_seconds == pytest.approx(121 / 30 + 5.0)
    editor.remove_clip(project.id, clip.id)
    assert database.get_timeline(project.id).tracks[0].clips == []
    assert database.get_timeline(project.id).duration_seconds == 0


def test_split_clip_preserves_source_and_timeline_continuity(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    clip = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=2, source_in=0, source_out=8, playback_rate=2,
    )
    left, right = editor.split_clip(project.id, clip.id, 4)

    assert left.source_in == 0
    assert left.source_out == pytest.approx(4)
    assert right.source_in == pytest.approx(4)
    assert right.source_out == 8
    assert left.timeline_start == 2
    assert right.timeline_start == 4
    assert database.get_timeline(project.id).duration_seconds == pytest.approx(6)
    assert len(database.list_revisions(project.id)) == 4


def test_split_rejects_points_outside_clip_or_too_close_to_edge(workspace):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    clip = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=3,
    )
    with pytest.raises(TimelineEditError, match="inside the clip"):
        editor.split_clip(project.id, clip.id, 0)
    with pytest.raises(TimelineEditError, match="inside the clip"):
        editor.split_clip(project.id, clip.id, 3)


def test_transition_requires_same_track_and_sufficient_overlap(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    first = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=5,
    )
    second = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=4, source_in=5, source_out=9,
    )
    transition = editor.add_transition(
        project.id, first.id, second.id,
        kind=TransitionKind.DISSOLVE, duration_seconds=1,
    )
    saved = database.get_timeline(project.id)
    assert saved.transitions == [transition]
    assert transition.duration_seconds == pytest.approx(1)


def test_transition_is_removed_when_a_linked_clip_is_removed(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    first = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=5,
    )
    second = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=4, source_in=5, source_out=9,
    )
    editor.add_transition(
        project.id, first.id, second.id,
        kind=TransitionKind.FADE, duration_seconds=1,
    )
    editor.remove_clip(project.id, first.id)
    assert database.get_timeline(project.id).transitions == []


def test_transition_validation_rejects_missing_clips_and_insufficient_overlap(workspace):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    first = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=4,
    )
    second = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=3, source_in=4, source_out=8,
    )
    with pytest.raises(ValueError, match="overlap"):
        Timeline(
            project_id=project.id,
            tracks=[track.model_copy(update={"clips": [
                first.model_copy(update={"timeline_start": 0}),
                second.model_copy(update={"timeline_start": 3}),
            ]})],
            transitions=[TimelineTransition(
                track_id=track.id, from_clip_id=first.id,
                to_clip_id=second.id, duration_seconds=2,
            )],
        )
    with pytest.raises(ValueError, match="not on the timeline"):
        Timeline(
            project_id=project.id,
            tracks=[track],
            transitions=[TimelineTransition(
                track_id=track.id, from_clip_id=first.id,
                to_clip_id=uuid4(), duration_seconds=0.5,
            )],
        )


def test_dependency_range_includes_both_transition_clips(workspace):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    first = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=1, source_in=0, source_out=5,
    )
    second = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=4, source_in=5, source_out=9,
    )
    editor.add_transition(
        project.id, first.id, second.id,
        kind=TransitionKind.DISSOLVE, duration_seconds=1,
    )
    assert editor.affected_range_for_clip(project.id, first.id) == (1.0, 8.0)


def test_archived_project_cannot_be_edited(workspace):
    _, manager, editor, project, _, _ = workspace
    manager.archive_project(project.id)
    with pytest.raises(TimelineEditError, match="active project"):
        editor.create_track(project.id, TrackKind.VIDEO, "Main")


def test_clip_audio_settings_are_validated_and_saved_as_revision(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    clip = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=8,
    )

    updated = editor.set_clip_audio(
        project.id, clip.id,
        audio_volume=0.6,
        audio_muted=False,
        audio_fade_in_seconds=1.0,
        audio_fade_out_seconds=2.0,
    )

    saved = database.get_timeline(project.id).tracks[0].clips[0]
    assert updated.audio_volume == pytest.approx(0.6)
    assert saved.audio_fade_in_seconds == pytest.approx(1.0)
    assert saved.audio_fade_out_seconds == pytest.approx(2.0)
    assert database.list_revisions(project.id)[-1].note == "Updated clip audio settings"


def test_clip_audio_settings_reject_invalid_volume_and_excessive_fades(workspace):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    clip = editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=3,
    )
    with pytest.raises(ValueError):
        editor.set_clip_audio(project.id, clip.id, audio_volume=3.0)
    with pytest.raises(ValueError, match="fade durations"):
        editor.set_clip_audio(
            project.id, clip.id,
            audio_fade_in_seconds=2.0,
            audio_fade_out_seconds=2.0,
        )


def test_audio_controls_reject_image_clips(workspace):
    _, _, editor, project, _, image = workspace
    track = editor.create_track(project.id, TrackKind.IMAGE, "Stills")
    clip = editor.add_clip(
        project.id, image.id, track.id,
        timeline_start=0, source_in=0, source_out=2,
    )
    with pytest.raises(TimelineEditError, match="only available"):
        editor.set_clip_audio(project.id, clip.id, audio_muted=True)



def test_caption_crud_is_validated_and_saved_as_revisions(workspace):
    database, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=8,
    )

    caption = editor.add_caption(
        project.id,
        text="Hello {world}",
        start_seconds=1.0,
        end_seconds=3.0,
        position="top",
        font_size=32,
        text_color="#12ABEF",
        background_color="#101010",
    )
    updated = editor.update_caption(
        project.id, caption.id, text="Updated caption", end_seconds=4.0
    )
    saved = database.get_timeline(project.id).captions[0]

    assert updated.text == "Updated caption"
    assert saved.end_seconds == pytest.approx(4.0)
    assert saved.position == "top"
    assert database.list_revisions(project.id)[-1].note == "Updated caption"

    editor.remove_caption(project.id, caption.id)
    assert database.get_timeline(project.id).captions == []


def test_caption_rejects_invalid_range_and_out_of_timeline_timing(workspace):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    editor.add_clip(
        project.id, video.id, track.id,
        timeline_start=0, source_in=0, source_out=3,
    )

    with pytest.raises(TimelineEditError, match="end time"):
        editor.add_caption(
            project.id, text="Bad", start_seconds=2, end_seconds=1
        )
    with pytest.raises(TimelineEditError, match="inside the current timeline"):
        editor.add_caption(
            project.id, text="Too long", start_seconds=1, end_seconds=4
        )


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), -float("inf")])
def test_add_clip_rejects_non_finite_positions_and_source_ranges(workspace, bad_value):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    with pytest.raises(TimelineEditError, match="must be finite"):
        editor.add_clip(
            project.id, video.id, track.id,
            timeline_start=bad_value, source_in=0, source_out=5,
        )
    with pytest.raises(TimelineEditError, match="must be finite"):
        editor.add_clip(
            project.id, video.id, track.id,
            timeline_start=0, source_in=0, source_out=bad_value,
        )


def test_add_clip_rejects_finite_values_that_overflow_frame_snapping(workspace):
    _, _, editor, project, video, _ = workspace
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    with pytest.raises(TimelineEditError, match="safe numeric range"):
        editor.add_clip(
            project.id, video.id, track.id,
            timeline_start=1e308, source_in=0, source_out=5,
        )

def test_replace_timeline_persists_generated_edit_as_active_revision(workspace):
    from ai.instruction_interpreter import InstructionInterpreter
    from ai.timeline_generator import TimelineGenerator

    database, _, editor, project, video, _ = workspace
    intent = InstructionInterpreter().interpret("Make a 5 second cinematic video")
    plan = TimelineGenerator().generate(
        project.id, [video], intent, frame_rate=30
    )

    saved = editor.replace_timeline(
        project.id, plan.timeline, note="Applied AI-generated edit"
    )

    active = database.get_timeline(project.id)
    assert active is not None
    assert active.model_dump(mode="json") == saved.model_dump(mode="json")
    assert active.tracks[0].clips[0].asset_id == video.id
    assert database.list_revisions(project.id)[-1].note == "Applied AI-generated edit"


def test_replace_timeline_rejects_assets_from_another_project(workspace):
    from ai.instruction_interpreter import InstructionInterpreter
    from ai.timeline_generator import TimelineGenerator

    _, _, editor, project, video, _ = workspace
    intent = InstructionInterpreter().interpret("Make a video")
    plan = TimelineGenerator().generate(project.id, [video], intent)
    foreign_timeline = plan.timeline.model_copy(update={"project_id": uuid4()})

    with pytest.raises(TimelineEditError, match="different project"):
        editor.replace_timeline(project.id, foreign_timeline)
