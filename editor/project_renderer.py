"""Select timeline rendering when a project has visible video or image timeline clips.

Projects with no timeline clips retain the Phase 4 upload-order fallback, so
existing projects continue to render while the new timeline workflow is adopted.
"""
from pathlib import Path

from core.database import Database
from core.models import MediaAsset, Project, TrackKind
from core.services.media_storage import MediaStorage
from editor.ffmpeg import FFmpeg, RenderService
from editor.timeline_render import TimelineRenderService


class ProjectRenderService:
    """Route projects with visible video/image clips through timeline rendering, otherwise use Phase 4."""

    def __init__(
        self,
        database: Database,
        storage: MediaStorage,
        output_root: str | Path,
        ffmpeg: FFmpeg | None = None,
    ) -> None:
        self.database = database
        self.storage = storage
        self.output_root = Path(output_root)
        self._legacy = RenderService(database, storage, output_root, ffmpeg)
        self._timeline = TimelineRenderService(database, storage, output_root, self._legacy.ffmpeg)

    def render_project(self, project: Project, assets: list[MediaAsset]):
        timeline = self.database.get_timeline(project.id)
        has_renderable_visual_clips = bool(
            timeline and any(
                track.kind in {TrackKind.VIDEO, TrackKind.IMAGE}
                and not track.hidden and not track.muted and track.clips
                for track in timeline.tracks
            )
        )
        if has_renderable_visual_clips:
            # Share the same process-local lock as the legacy renderer: only one
            # CPU-heavy render may run at a time in this application process.
            with self._legacy._lock:
                return self._timeline.render_project(project, timeline, assets)
        return self._legacy.render_project(project, assets)

    @property
    def ffmpeg(self) -> FFmpeg:
        return self._legacy.ffmpeg
