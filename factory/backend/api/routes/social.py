"""Account-scoped Social Hub. Every mutation here is local or uses an in-process mock."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy.orm import Session

from factory.backend.core import ffmpeg
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError, account_id
from factory.backend.services import ready_videos as ready
from factory.backend.services import social_hub as hub
from factory.backend.services import social_grants
from factory.backend.services import social_templates
from factory.backend.services.config_service import resolve_for_account

router = APIRouter(prefix="/api/accounts/{slug}/social", tags=["social hub"])
batch_router = APIRouter(prefix="/api/social/batches", tags=["social hub"])
Identifier = Annotated[str, Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]
Version = Annotated[StrictInt, Field(ge=1)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Link(Body):
    platform: str = Field(max_length=12)
    external_id: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=100)
    scopes: list[Annotated[str, Field(min_length=1,max_length=200)]] = Field(max_length=12)
    expected_version: Version | None = None


class Revoke(Body):
    expected_version: Version


class Master(Body):
    item_id: Identifier
    edit_id: Identifier
    artifact_id: Identifier
    decision_id: Identifier
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rights_version: Version


class Destination(Body):
    connection_id: Identifier
    version: Version
    text: str = Field(min_length=1,max_length=120)
    settings: dict[Annotated[str, Field(max_length=40)], Annotated[str, Field(max_length=60)]] = Field(default_factory=dict, max_length=8)


class Plan(Body):
    request_id: UUID
    master: Master
    targets: list[Destination] = Field(min_length=1,max_length=12)
    local_time: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
    timezone: str = Field(min_length=1,max_length=80)


class Template(Body):
    id: Identifier | None = None
    expected_version: Version | None = None
    platform: str = Field(max_length=12)
    name: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=120)
    settings: dict[str, Annotated[str, Field(max_length=60)]] = Field(default_factory=dict, max_length=8)


class TimeChange(Body):
    request_id: UUID
    expected_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    local_time: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
    timezone: str = Field(min_length=1, max_length=80)


class BatchEntry(Body):
    slug: str = Field(min_length=1, max_length=80)
    plan: Plan


class BatchPreview(Body):
    entries: list[BatchEntry] = Field(min_length=1, max_length=50)


class BatchSubmit(BatchPreview):
    preview_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def _scope(request, slug):
    engine = request.app.state.engine
    return engine, _call(account_id, engine, slug)


def _zone(engine, slug):
    with Session(engine) as session:
        return str(resolve_for_account(session, slug)[1].config.account.timezone)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ReviewError as exc:
        raise HTTPException(exc.status, detail={"code":exc.code, "message":exc.message}) from exc


@router.get("")
def overview(slug: str, request: Request):
    engine, account = _scope(request, slug)
    data = _call(hub.overview, engine, account, _zone(engine, slug))
    if request.app.state.settings.socpublic_enabled:
        data["socpublic_enabled"] = True
    return data


@router.get("/ready-videos")
def ready_videos(slug: str, request: Request, response: Response):
    engine, account = _scope(request, slug)
    settings = request.app.state.settings
    response.headers["Cache-Control"] = "private, no-store"
    return _call(ready.overview, engine, MediaPaths(settings.media_dir), account, slug, _zone(engine, slug),
                 posters=ffmpeg.locate(settings.ffmpeg_candidates()) is not None)


@router.get("/ready-videos/{job_id}/poster")
def ready_poster(slug: str, job_id: Identifier, request: Request):
    engine, account = _scope(request, slug)
    settings = request.app.state.settings
    image = _call(ready.poster, engine, MediaPaths(settings.media_dir), account, job_id,
                  ffmpeg.locate(settings.ffmpeg_candidates()))
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/autopilot")
def autopilot_status(slug: str, request: Request):
    from factory.backend.services.autopilot import snapshot

    return _call(snapshot, *_scope(request, slug), request.app.state.settings, _zone(request.app.state.engine, slug))


@router.put("/connections")
def link(slug: str, body: Link, request: Request):
    return _call(hub.link, *_scope(request, slug), body.model_dump())


@router.post("/connections/{connection_id}/revoke")
def revoke(slug: str, connection_id: Identifier, body: Revoke, request: Request):
    return _call(hub.revoke, *_scope(request, slug), connection_id, body.expected_version)


@router.get("/connections/{connection_id}/diagnosis")
def diagnose(slug: str, connection_id: Identifier, request: Request, response: Response,
             expected_version: Annotated[int | None, Query(ge=1)] = None):
    response.headers["Cache-Control"] = "no-store"
    return _call(social_grants.cached_diagnosis, *_scope(request, slug), connection_id,
                 expected_version=expected_version)


@router.post("/plans")
def plan(slug: str, body: Plan, request: Request):
    engine, account = _scope(request, slug)
    return _call(hub.schedule, engine, MediaPaths(request.app.state.settings.media_dir), account,
                 body.model_dump(mode="json", exclude_unset=True), _zone(engine, slug))


@router.post("/jobs/{job_id}/simulate")
def simulate(slug: str, job_id: Identifier, request: Request, body: Body | None = None):
    engine, account = _scope(request, slug)
    return _call(hub.run_now, engine, MediaPaths(request.app.state.settings.media_dir), account, job_id)


@router.post("/jobs/{job_id}/cancel")
def cancel(slug: str, job_id: Identifier, request: Request, body: Body | None = None):
    return _call(hub.cancel, *_scope(request, slug), job_id)


@router.put("/templates")
def save_template(slug: str, body: Template, request: Request):
    return _call(social_templates.save, *_scope(request, slug), body.model_dump())


@router.post("/templates/{template_id}/archive")
def archive_template(slug: str, template_id: Identifier, body: Revoke, request: Request):
    return _call(social_templates.archive, *_scope(request, slug), template_id, body.expected_version)


@router.post("/jobs/{job_id}/reschedule")
def reschedule(slug: str, job_id: Identifier, body: TimeChange, request: Request):
    engine, account = _scope(request, slug)
    return _call(hub.reschedule, engine, MediaPaths(request.app.state.settings.media_dir), account, job_id,
                 body.model_dump(mode="json"), _zone(engine, slug))


def _batch(request, body, digest=None):
    entries = [entry.model_dump(mode="json", exclude_unset=True) for entry in body.entries]
    return _call(hub.batch, request.app.state.engine, MediaPaths(request.app.state.settings.media_dir),
                 entries, preview_sha256=digest)


@batch_router.post("/preview")
def preview_batch(body: BatchPreview, request: Request):
    return _batch(request, body)


@batch_router.post("")
def confirm_batch(body: BatchSubmit, request: Request):
    return _batch(request, body, body.preview_sha256)
