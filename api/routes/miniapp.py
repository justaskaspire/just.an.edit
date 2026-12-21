"""Authenticated API endpoints used by the Telegram Mini App."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.miniapp_auth import require_miniapp_owner
from core.models import TrackKind
from core.runtime import Runtime

router = APIRouter(prefix="/api/miniapp", tags=["miniapp"])


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class TrackCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: TrackKind


def _runtime(request: Request) -> Runtime:
    return request.app.state.runtime


@router.get("/projects")
async def list_projects(request: Request, _: int = Depends(require_miniapp_owner)):
    runtime = _runtime(request)
    return [
        project.model_dump(mode="json")
        for project in runtime.project_manager.list_projects(include_archived=False)
    ]


@router.post("/projects", status_code=201)
async def create_project(
    payload: ProjectCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    try:
        project = runtime.project_manager.create_project(payload.title)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return project.model_dump(mode="json")


@router.get("/projects/{project_id}/timeline")
async def get_timeline(
    project_id: UUID,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status.value != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    timeline = runtime.timeline_editor.get_timeline(project_id)
    media = runtime.database.list_media_assets(project_id)
    return {
        "timeline": timeline.model_dump(mode="json"),
        "media": [asset.model_dump(mode="json") for asset in media],
    }


@router.post("/projects/{project_id}/tracks", status_code=201)
async def create_track(
    project_id: UUID,
    payload: TrackCreate,
    request: Request,
    _: int = Depends(require_miniapp_owner),
):
    runtime = _runtime(request)
    project = runtime.project_manager.get_project(project_id)
    if project is None or project.status.value != "active":
        raise HTTPException(status_code=404, detail="Active project not found")
    try:
        track = runtime.timeline_editor.create_track(project_id, payload.kind, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return track.model_dump(mode="json")
