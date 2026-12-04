"""Local Avatar Studio API. All handles are resolved in the selected account."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from factory.backend.api.routes import review
from factory.backend.avatar import handoff, service, speech
from factory.backend.avatar.runtime import PROFILES, STAGE, VRAM_MB
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import cancel_in
from factory.backend.review.openedit import runtime_sha

router = APIRouter(prefix="/api/accounts/{slug}/avatar",tags=["avatar"])
ID = Annotated[str, Path(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]


class Handoff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def invoke(call, *args):
    try:
        return call(*args)
    except service.AvatarError as error:
        raise HTTPException(error.status,detail={"code":error.code,"message":error.code}) from error


@router.get("")
def dashboard(slug: str, request: Request):
    engine, _, account = review._ctx(request,slug)
    settings = request.app.state.settings
    unavailable = None
    try:
        service.readiness(settings)
    except ValueError as exc:
        unavailable = str(exc)
    except OSError:
        unavailable = "AVATAR_MODEL_UNREADABLE"
    with engine.connect() as conn:
        jobs = conn.execute(select(Job.__table__).where(Job.stage==STAGE, Job.account_id==account)
                            .order_by(Job.created_at.desc(),Job.id.desc()).limit(30)).mappings().all()
        return {"available":unavailable is None,"reason":unavailable,
                "speech_configured": speech.available(settings),
                "speech_profiles": speech.configured_profiles(settings),
                "openedit_configured":runtime_sha(settings.openedit_manifest) is not None,
                "profiles":PROFILES,"vram_admission_mb":VRAM_MB,"jobs":[service.summary(conn,account,j) for j in jobs]}


@router.get("/characters")
def available_characters(slug: str, request: Request):
    engine, _, account = review._ctx(request, slug)
    with engine.connect() as conn:
        return service.characters(conn, account)


@router.post("/speech", responses={200: {"content": {"audio/wav": {}}}}, response_class=Response)
def synthesize_speech(slug: str, body: speech.SpeechRequest, request: Request):
    engine, _, account = review._ctx(request, slug)
    wav = invoke(speech.for_character, engine, request.app.state.settings, account, body)
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "private, no-store"})


@router.post("/jobs",status_code=202)
def enqueue(slug: str, body: service.Generation, request: Request):
    engine, _, account = review._ctx(request,slug)
    return invoke(service.enqueue,engine,request.app.state.settings,account,body)


@router.post("/jobs/{job_id}/cancel")
def cancel(slug: str, job_id: ID, request: Request):
    engine, _, account = review._ctx(request,slug)
    with write_transaction(engine) as conn:
        invoke(service.job,conn,account,job_id)
        return {"cancelled":cancel_in(conn,job_id)}


@router.get("/jobs/{job_id}/video")
def video(slug: str, job_id: ID, request: Request):
    engine, paths, account = review._ctx(request,slug)
    with engine.connect() as conn:
        _, source=invoke(service.completed,conn,account,job_id)
    path=invoke(service.file_verified,paths,account,source)
    return FileResponse(path,media_type="video/mp4",headers={"ETag":f'"{source["sha256"]}"',"Cache-Control":"private, no-cache"})


@router.post("/jobs/{job_id}/review")
def send_to_review(slug: str, job_id: ID, body: Handoff, request: Request):
    engine, _, account = review._ctx(request,slug)
    return invoke(handoff.submit,engine,request.app.state.settings,account,job_id,body.sha256)
