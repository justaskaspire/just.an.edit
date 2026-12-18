from uuid import uuid4

import pytest
from pydantic import ValidationError

from core.models import (
    Clip,
    MediaAsset,
    MediaKind,
    Project,
    RenderJob,
    RenderStatus,
    Timeline,
    Track,
    TrackKind,
)


def test_project_gets_id_and_timezone_aware_timestamps() -> None:
    project = Project(title="Travel edit")

    assert project.id is not None
    assert project.created_at.tzinfo is not None
    assert project.updated_at.tzinfo is not None


def test_media_asset_rejects_negative_size() -> None:
    with pytest.raises(ValidationError):
        MediaAsset(
            project_id=uuid4(),
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key="uploads/clip.mp4",
            size_bytes=-1,
        )


def test_clip_validates_source_range_and_calculates_duration() -> None:
    clip = Clip(
        asset_id=uuid4(),
        timeline_start=2.0,
        source_in=1.0,
        source_out=9.0,
        playback_rate=2.0,
    )

    assert clip.source_duration == 8.0
    assert clip.timeline_duration == 4.0

    with pytest.raises(ValidationError):
        Clip(asset_id=uuid4(), source_in=5.0, source_out=5.0)


def test_track_uses_independent_clip_list() -> None:
    first = Track(name="Main video", kind=TrackKind.VIDEO)
    second = Track(name="Music", kind=TrackKind.AUDIO)

    first.clips.append(
        Clip(asset_id=uuid4(), timeline_start=0, source_out=3.5)
    )

    assert len(first.clips) == 1
    assert second.clips == []


def test_timeline_and_render_job_link_to_project() -> None:
    project_id = uuid4()
    timeline = Timeline(project_id=project_id)
    job = RenderJob(project_id=project_id)

    assert timeline.project_id == project_id
    assert job.project_id == project_id
    assert job.status == RenderStatus.QUEUED
    assert job.progress_percent == 0


def test_models_reject_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Project(title="Test", unexpected_field=True)
