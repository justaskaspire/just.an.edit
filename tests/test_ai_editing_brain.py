import math
from uuid import uuid4

import pytest

from ai.instruction_interpreter import InstructionInterpreter
from ai.media_analyzer import MediaAnalyzer
from ai.timeline_generator import TimelineGenerator
from ai.models import MediaAnalysis, Pace
from core.models import MediaAsset, MediaKind, TrackKind


def test_interpreter_extracts_explicit_editing_preferences():
    intent = InstructionInterpreter().interpret(
        "Make a fast-paced cinematic travel video, 30 seconds, 9:16, add music and captions"
    )
    assert intent.style == "cinematic"
    assert intent.pace == Pace.FAST
    assert intent.target_duration_seconds == 30
    assert intent.aspect_ratio == "9:16"
    assert intent.include_music is True
    assert intent.include_captions is True
    assert intent.unresolved_questions



@pytest.mark.parametrize("duration_text", ["30s", "30 sec", "30secs", "30 seconds", "30.5s", "30-second", "30-second video", "+30s", "1 minute", "1 min", "1.5 minutes"])
def test_interpreter_accepts_compact_duration_units(duration_text):
    intent = InstructionInterpreter().interpret(f"Make a video for {duration_text}")
    expected = (90 if "1.5" in duration_text else 60) if "min" in duration_text else (30.5 if "30.5" in duration_text else 30)
    assert intent.target_duration_seconds == expected


@pytest.mark.parametrize("duration_text", ["0s", "3601 seconds", "61 minutes", "-30s", "-1 minute"])
def test_interpreter_rejects_out_of_range_or_negative_target_durations(duration_text):
    with pytest.raises(ValueError, match="Target duration must be greater than 0"):
        InstructionInterpreter().interpret(f"Make a video for {duration_text}")


def test_interpreter_does_not_match_duration_unit_prefixes():
    intent = InstructionInterpreter().interpret("Make a video for 30secondsx")
    assert intent.target_duration_seconds is None


def test_interpreter_does_not_guess_unspecified_preferences():
    intent = InstructionInterpreter().interpret("Make a video from my clips")
    assert intent.style is None
    assert intent.include_music is None
    assert intent.include_captions is None
    assert intent.aspect_ratio is None


def test_interpreter_rejects_empty_or_oversized_instructions():
    parser = InstructionInterpreter()
    with pytest.raises(ValueError):
        parser.interpret("   ")
    with pytest.raises(ValueError):
        parser.interpret("x" * 4001)


def test_media_analyzer_reports_metadata_without_scene_claims():
    project_id = uuid4()
    asset = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=8, width=1920, height=1080, frame_rate=30, has_audio=False,
    )
    result = MediaAnalyzer().analyze([asset])[0]
    assert result.duration_seconds == 8
    assert result.width == 1920
    assert any("no audio" in item for item in result.observations)
    assert not hasattr(result, "scene_description")


def test_timeline_generator_builds_sequential_editable_visual_timeline():
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="one.mp4", storage_key="one.mp4", size_bytes=10,
        duration_seconds=5,
    )
    still = MediaAsset(
        project_id=project_id, kind=MediaKind.IMAGE,
        original_filename="two.jpg", storage_key="two.jpg", size_bytes=10,
    )
    intent = InstructionInterpreter().interpret("Make a calm video")
    plan = TimelineGenerator().generate(project_id, [video, still], intent)
    assert plan.timeline.duration_seconds == pytest.approx(8.5)
    assert [track.kind for track in plan.timeline.tracks] == [TrackKind.VIDEO, TrackKind.IMAGE]
    assert plan.timeline.tracks[1].clips[0].timeline_start == pytest.approx(5)


def test_timeline_generator_respects_target_duration_and_warns_if_short():
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=4,
    )
    intent = InstructionInterpreter().interpret("Make a 10 second video")
    plan = TimelineGenerator().generate(project_id, [video], intent)
    assert plan.timeline.duration_seconds == pytest.approx(4)
    assert any(w.code == "target_duration_unmet" for w in plan.warnings)


def test_timeline_generator_uses_music_only_when_requested():
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=5,
    )
    music = MediaAsset(
        project_id=project_id, kind=MediaKind.AUDIO,
        original_filename="music.mp3", storage_key="music.mp3", size_bytes=10,
        duration_seconds=20,
    )
    intent = InstructionInterpreter().interpret("Make a video with background music")
    plan = TimelineGenerator().generate(project_id, [video, music], intent)
    audio_tracks = [t for t in plan.timeline.tracks if t.kind == TrackKind.AUDIO]
    assert len(audio_tracks) == 1
    assert audio_tracks[0].clips[0].timeline_duration == pytest.approx(5)


def test_editing_intent_rejects_non_finite_or_unbounded_fields():
    from pydantic import ValidationError
    from ai.models import EditingIntent

    with pytest.raises(ValidationError):
        EditingIntent(
            original_instruction="Make a video",
            target_duration_seconds=float("nan"),
        )
    with pytest.raises(ValidationError):
        EditingIntent(
            original_instruction="Make a video",
            transition="x" * 41,
        )
    with pytest.raises(ValidationError):
        EditingIntent(
            original_instruction="Make a video",
            constraints=["constraint"] * 21,
        )


@pytest.mark.parametrize("bad_duration", [float("nan"), float("inf")])
def test_timeline_generator_skips_video_with_non_finite_duration(bad_duration):
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="corrupt.mp4", storage_key="corrupt.mp4", size_bytes=10,
        duration_seconds=5,
    ).model_copy(update={"duration_seconds": bad_duration})
    still = MediaAsset(
        project_id=project_id, kind=MediaKind.IMAGE,
        original_filename="still.jpg", storage_key="still.jpg", size_bytes=10,
    )
    intent = InstructionInterpreter().interpret("Make a video")
    plan = TimelineGenerator().generate(project_id, [video, still], intent)
    assert all(track.kind != TrackKind.VIDEO for track in plan.timeline.tracks)
    assert any(w.code == "invalid_video_duration" for w in plan.warnings)


def test_timeline_generator_skips_audio_with_non_finite_duration():
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=5,
    )
    audio = MediaAsset(
        project_id=project_id, kind=MediaKind.AUDIO,
        original_filename="corrupt.mp3", storage_key="corrupt.mp3", size_bytes=10,
        duration_seconds=5,
    ).model_copy(update={"duration_seconds": float("nan")})
    intent = InstructionInterpreter().interpret("Make a video with background music")
    plan = TimelineGenerator().generate(project_id, [video, audio], intent)
    assert all(track.kind != TrackKind.AUDIO for track in plan.timeline.tracks)
    assert any(w.code == "invalid_audio_duration" for w in plan.warnings)


def test_media_analyzer_excludes_non_finite_metadata():
    project_id = uuid4()
    asset = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="bad-metadata.mp4", storage_key="bad-metadata.mp4", size_bytes=10,
        duration_seconds=5, frame_rate=30,
    ).model_copy(update={"duration_seconds": float("nan"), "frame_rate": float("inf")})
    result = MediaAnalyzer().analyze([asset])[0]
    assert result.duration_seconds is None
    assert result.frame_rate is None
    assert any("Duration metadata is invalid" in item for item in result.observations)
    assert any("Frame-rate metadata is invalid" in item for item in result.observations)


@pytest.mark.parametrize("bad_frame_rate", [float("nan"), float("inf"), 0, 241])
def test_timeline_generator_rejects_invalid_timeline_frame_rate(bad_frame_rate):
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=5,
    )
    intent = InstructionInterpreter().interpret("Make a video")
    with pytest.raises(ValueError, match="Timeline frame rate"):
        TimelineGenerator().generate(project_id, [video], intent, frame_rate=bad_frame_rate)


def test_media_analysis_model_rejects_non_finite_numeric_values():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        MediaAnalysis(
            asset_id=uuid4(), filename="clip.mp4", kind="video",
            duration_seconds=float("nan"),
        )
    with pytest.raises(ValidationError):
        MediaAnalysis(
            asset_id=uuid4(), filename="clip.mp4", kind="video",
            frame_rate=float("inf"),
        )


def test_timeline_generator_skips_clip_that_would_overflow_timeline():
    project_id = uuid4()
    first = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="first.mp4", storage_key="first.mp4", size_bytes=10,
        duration_seconds=5,
    ).model_copy(update={"duration_seconds": 1e308})
    second = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="second.mp4", storage_key="second.mp4", size_bytes=10,
        duration_seconds=5,
    ).model_copy(update={"duration_seconds": 1e308})
    intent = InstructionInterpreter().interpret("Make a video")
    plan = TimelineGenerator().generate(project_id, [first, second], intent)
    video_clips = [
        clip for track in plan.timeline.tracks if track.kind == TrackKind.VIDEO
        for clip in track.clips
    ]
    assert len(video_clips) == 1
    assert math.isfinite(plan.timeline.duration_seconds)
    assert any(w.code == "timeline_duration_overflow" for w in plan.warnings)


def test_timeline_generator_rejects_boolean_frame_rate():
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=5,
    )
    intent = InstructionInterpreter().interpret("Make a video")
    with pytest.raises(ValueError, match="Timeline frame rate"):
        TimelineGenerator().generate(project_id, [video], intent, frame_rate=True)


def test_timeline_generator_does_not_invent_unknown_audio_duration():
    project_id = uuid4()
    video = MediaAsset(
        project_id=project_id, kind=MediaKind.VIDEO,
        original_filename="clip.mp4", storage_key="clip.mp4", size_bytes=10,
        duration_seconds=5,
    )
    audio = MediaAsset(
        project_id=project_id, kind=MediaKind.AUDIO,
        original_filename="unknown.mp3", storage_key="unknown.mp3", size_bytes=10,
        duration_seconds=5,
    ).model_copy(update={"duration_seconds": None})
    intent = InstructionInterpreter().interpret("Make a video with background music")
    plan = TimelineGenerator().generate(project_id, [video, audio], intent)
    assert all(track.kind != TrackKind.AUDIO for track in plan.timeline.tracks)
    assert any(w.code == "missing_audio_duration" for w in plan.warnings)


def test_core_media_and_timeline_models_reject_non_finite_values():
    from pydantic import ValidationError
    from core.models import Clip, Timeline

    project_id = uuid4()
    asset_id = uuid4()
    with pytest.raises(ValidationError):
        MediaAsset(
            project_id=project_id, kind=MediaKind.VIDEO,
            original_filename="bad.mp4", storage_key="bad.mp4", size_bytes=1,
            duration_seconds=float("nan"),
        )
    with pytest.raises(ValidationError):
        Clip(
            asset_id=asset_id, timeline_start=0,
            source_in=float("nan"), source_out=5,
        )
    with pytest.raises(ValidationError):
        Clip(
            asset_id=asset_id, timeline_start=0,
            source_in=0, source_out=float("inf"),
        )
    with pytest.raises(ValidationError):
        Timeline(
            project_id=project_id, frame_rate=float("nan"),
        )
    with pytest.raises(ValidationError):
        Timeline(
            project_id=project_id, duration_seconds=float("inf"),
        )


def test_clip_rejects_overflowed_timeline_duration_and_end():
    from pydantic import ValidationError
    from core.models import Clip, Timeline, Track, TrackKind

    project_id = uuid4()
    asset_id = uuid4()
    with pytest.raises(ValidationError, match="durations must be finite"):
        Clip(
            asset_id=asset_id, timeline_start=0,
            source_in=0, source_out=1e308, playback_rate=1e-320,
        )

    clip = Clip(
        asset_id=asset_id, timeline_start=1e308,
        source_in=0, source_out=1e308,
    )
    track = Track(name="Overflow", kind=TrackKind.VIDEO, clips=[clip])
    with pytest.raises(ValidationError, match="timeline end must be finite"):
        Timeline(project_id=project_id, tracks=[track])
