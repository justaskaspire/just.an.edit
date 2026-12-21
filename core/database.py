"""SQLite persistence for project and editing state.

Media bytes are deliberately stored outside SQLite. This module stores only
metadata and structured project state.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from uuid import UUID

from core.models import MediaAsset, Project, ProjectFolder, ProjectRevision, RenderJob, Timeline


SCHEMA = """
CREATE TABLE IF NOT EXISTS project_folders (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    folder_id TEXT REFERENCES project_folders(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_media_assets_project ON media_assets(project_id);

CREATE TABLE IF NOT EXISTS timelines (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE REFERENCES projects(id) ON DELETE CASCADE,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS render_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_render_jobs_project ON render_jobs(project_id);

CREATE TABLE IF NOT EXISTS project_revisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    revision_number INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE(project_id, revision_number)
);
CREATE INDEX IF NOT EXISTS idx_revisions_project ON project_revisions(project_id);
"""


class Database:
    """Small synchronous SQLite repository for the initial single-process app."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._is_memory = str(path) == ":memory:"
        self._database_target = (
            f"file:just_an_edit_{id(self)}?mode=memory&cache=shared"
            if self._is_memory
            else str(self.path)
        )
        # Keep one connection alive so a shared in-memory database survives
        # the short-lived connections opened by each repository operation.
        self._anchor = (
            sqlite3.connect(self._database_target, uri=True, timeout=10)
            if self._is_memory
            else None
        )
        if self._anchor is not None:
            self._anchor.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        if not self._is_memory:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            self._database_target,
            uri=self._is_memory,
            timeout=10,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def close(self) -> None:
        """Release the anchor connection used by an in-memory database."""
        if self._anchor is not None:
            self._anchor.close()
            self._anchor = None

    def initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(SCHEMA)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(projects)")}
            if "folder_id" not in columns:
                connection.execute("ALTER TABLE projects ADD COLUMN folder_id TEXT REFERENCES project_folders(id) ON DELETE SET NULL")



    def save_project_bundle(
        self,
        project: Project,
        timeline: Timeline,
        media_assets: list[MediaAsset],
        revision: ProjectRevision,
    ) -> None:
        """Persist a duplicated project and its initial state in one transaction."""
        if timeline.project_id != project.id or revision.project_id != project.id:
            raise ValueError("Project bundle contains mismatched project IDs")
        if any(asset.project_id != project.id for asset in media_assets):
            raise ValueError("Project bundle contains media from another project")
        with self._connection() as connection:
            payload = project.model_dump(mode="json")
            connection.execute(
                """INSERT INTO projects
                   (id, title, status, created_at, updated_at, folder_id)
                   VALUES (:id, :title, :status, :created_at, :updated_at, :folder_id)""",
                payload,
            )
            connection.execute(
                "INSERT INTO timelines (id, project_id, payload) VALUES (?, ?, ?)",
                (str(timeline.id), str(project.id), timeline.model_dump_json()),
            )
            for asset in media_assets:
                connection.execute(
                    """INSERT INTO media_assets (id, project_id, payload, created_at)
                       VALUES (?, ?, ?, ?)""",
                    (str(asset.id), str(project.id), asset.model_dump_json(),
                     asset.created_at.isoformat()),
                )
            connection.execute(
                """INSERT INTO project_revisions
                   (id, project_id, revision_number, created_at, payload)
                   VALUES (?, ?, ?, ?, ?)""",
                (str(revision.id), str(project.id), revision.revision_number,
                 revision.created_at.isoformat(), revision.model_dump_json()),
            )

    def save_project_folder(self, folder: ProjectFolder) -> None:
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO project_folders (id, name, created_at) VALUES (?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name""",
                (str(folder.id), folder.name, folder.created_at.isoformat()),
            )

    def list_project_folders(self) -> list[ProjectFolder]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, name, created_at FROM project_folders ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [ProjectFolder.model_validate(dict(row)) for row in rows]

    def get_project_folder(self, folder_id: UUID) -> ProjectFolder | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, name, created_at FROM project_folders WHERE id = ?",
                (str(folder_id),),
            ).fetchone()
        return ProjectFolder.model_validate(dict(row)) if row else None

    def save_project(self, project: Project) -> None:
        payload = project.model_dump(mode="json")
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO projects (id, title, status, created_at, updated_at, folder_id)
                   VALUES (:id, :title, :status, :created_at, :updated_at, :folder_id)
                   ON CONFLICT(id) DO UPDATE SET
                     title=excluded.title, status=excluded.status,
                     updated_at=excluded.updated_at, folder_id=excluded.folder_id""",
                payload,
            )

    def get_project(self, project_id: UUID) -> Project | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE id = ?", (str(project_id),)
            ).fetchone()
        if row is None:
            return None
        return Project.model_validate(dict(row))

    def list_projects(self, *, include_archived: bool = True) -> list[Project]:
        """Return projects ordered by most recently updated first."""
        query = "SELECT * FROM projects"
        parameters: tuple[str, ...] = ()
        if not include_archived:
            query += " WHERE status = ?"
            parameters = ("active",)
        query += " ORDER BY updated_at DESC, created_at DESC"
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [Project.model_validate(dict(row)) for row in rows]

    def save_media_asset(self, asset: MediaAsset) -> None:
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO media_assets (id, project_id, payload, created_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET payload=excluded.payload""",
                (
                    str(asset.id),
                    str(asset.project_id),
                    asset.model_dump_json(),
                    asset.created_at.isoformat(),
                ),
            )

    def list_media_assets(self, project_id: UUID) -> list[MediaAsset]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT payload FROM media_assets WHERE project_id = ? ORDER BY created_at",
                (str(project_id),),
            ).fetchall()
        return [MediaAsset.model_validate_json(row["payload"]) for row in rows]

    def save_timeline(self, timeline: Timeline) -> None:
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO timelines (id, project_id, payload) VALUES (?, ?, ?)
                   ON CONFLICT(project_id) DO UPDATE SET
                     id=excluded.id, payload=excluded.payload""",
                (str(timeline.id), str(timeline.project_id), timeline.model_dump_json()),
            )

    def get_timeline(self, project_id: UUID) -> Timeline | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT payload FROM timelines WHERE project_id = ?",
                (str(project_id),),
            ).fetchone()
        if row is None:
            return None
        return Timeline.model_validate_json(row["payload"])

    def save_render_job(self, job: RenderJob) -> None:
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO render_jobs (id, project_id, status, created_at, payload)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     status=excluded.status, payload=excluded.payload""",
                (
                    str(job.id), str(job.project_id), str(job.status),
                    job.created_at.isoformat(), job.model_dump_json(),
                ),
            )

    def get_render_job(self, job_id: UUID) -> RenderJob | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT payload FROM render_jobs WHERE id = ?", (str(job_id),)
            ).fetchone()
        if row is None:
            return None
        return RenderJob.model_validate_json(row["payload"])

    def list_render_jobs(self, project_id: UUID) -> list[RenderJob]:
        """Return a project's render jobs from oldest to newest."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT payload FROM render_jobs WHERE project_id = ? ORDER BY created_at",
                (str(project_id),),
            ).fetchall()
        return [RenderJob.model_validate_json(row["payload"]) for row in rows]

    def save_revision(self, revision: ProjectRevision) -> None:
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO project_revisions
                   (id, project_id, revision_number, created_at, payload)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    str(revision.id), str(revision.project_id), revision.revision_number,
                    revision.created_at.isoformat(), revision.model_dump_json(),
                ),
            )


    def save_timeline_revision(
        self, timeline: Timeline, *, note: str | None = None
    ) -> ProjectRevision:
        """Atomically persist a timeline autosave and its revision snapshot."""
        from core.models.entities import utc_now

        with self._connection() as connection:
            project_row = connection.execute(
                "SELECT id FROM projects WHERE id = ?", (str(timeline.project_id),)
            ).fetchone()
            if project_row is None:
                raise ValueError("Project does not exist")

            row = connection.execute(
                "SELECT COALESCE(MAX(revision_number), 0) AS latest "
                "FROM project_revisions WHERE project_id = ?",
                (str(timeline.project_id),),
            ).fetchone()
            revision = ProjectRevision(
                project_id=timeline.project_id,
                revision_number=int(row["latest"]) + 1,
                timeline_snapshot=timeline.model_dump(mode="json"),
                note=note or "Autosaved timeline",
            )
            connection.execute(
                """INSERT INTO timelines (id, project_id, payload) VALUES (?, ?, ?)
                   ON CONFLICT(project_id) DO UPDATE SET
                     id=excluded.id, payload=excluded.payload""",
                (str(timeline.id), str(timeline.project_id), timeline.model_dump_json()),
            )
            connection.execute(
                """INSERT INTO project_revisions
                   (id, project_id, revision_number, created_at, payload)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    str(revision.id), str(revision.project_id), revision.revision_number,
                    revision.created_at.isoformat(), revision.model_dump_json(),
                ),
            )
            connection.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (utc_now().isoformat(), str(timeline.project_id)),
            )
        return revision

    def get_revision(
        self, project_id: UUID, revision_number: int
    ) -> ProjectRevision | None:
        with self._connection() as connection:
            row = connection.execute(
                """SELECT payload FROM project_revisions
                   WHERE project_id = ? AND revision_number = ?""",
                (str(project_id), revision_number),
            ).fetchone()
        if row is None:
            return None
        return ProjectRevision.model_validate_json(row["payload"])

    def list_revisions(self, project_id: UUID) -> list[ProjectRevision]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT payload FROM project_revisions WHERE project_id = ?
                   ORDER BY revision_number""",
                (str(project_id),),
            ).fetchall()
        return [ProjectRevision.model_validate_json(row["payload"]) for row in rows]
