"""Queue and workers: a read view of the Phase 3 tables plus the queue's own actions.

The UI never keeps its own copy of job state; it polls these endpoints and
every action goes through JobQueue, which enforces the transition table.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, select

from factory.backend.api import deps
from factory.backend.core import comfy_wire
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import is_alive
from factory.backend.database.models import Account, GpuLockRecord, Job, Publication, PublicationAttempt, Worker, YouTubeTransfer, YouTubeUploadObservation
from factory.backend.discovery.config import youtube_config
from factory.backend.discovery.quota import bucket_status
from factory.backend.jobs.queue import X_UPLOAD_STAGE, YOUTUBE_UPLOAD_STAGE, JobNotFound, JobQueue, JobSpec
from factory.backend.jobs.states import ACTIVE, InvalidTransition, JobState, ResourceClass
from factory.backend.settings import Settings
from factory.backend.workers.gpu_lock import gpu_lock_status
from factory.backend.workers.registry import LIVE_STATES

router = APIRouter(prefix="/api", tags=["queue"])

EngineDep = Annotated[Engine, Depends(deps.engine)]
QueueDep = Annotated[JobQueue, Depends(deps.queue)]
SettingsDep = Annotated[Settings, Depends(deps.settings)]

# Pipeline order shown by the job stepper (report section B). A job's stage
# name starts with one of these; later phases register real stages.
PIPELINE = ["discover", "ingest", "transcribe", "analyze", "render", "publish"]


class DiagnosticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["noop", "sleep", "fail", "gpu_hold"] = "sleep"
    seconds: float = Field(default=5.0, ge=0, le=600)


def job_view(row: Any) -> dict[str, Any]:
    stage = row["stage"]
    family = "publish" if stage in (YOUTUBE_UPLOAD_STAGE, X_UPLOAD_STAGE, "s3.social.mock") else stage.split(".", 1)[0]
    result = {
        "id": row["id"],
        "stage": stage,
        "pipeline_step": family if family in PIPELINE else None,
        "resource_class": row["resource_class"],
        "state": row["state"],
        "priority": row["priority"],
        "attempts": row["attempts"],
        "max_attempts": row["max_attempts"],
        "pipeline_id": row["pipeline_id"],
        "account_id": row["account_id"],
        "lease_owner": row["lease_owner"],
        "error_class": row["error_class"],
        "last_error": row["last_error"],
        "result": row["result"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "started_at": row["started_at"].isoformat() if row["started_at"] else None,
        "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None,
        "next_attempt_at": row["next_attempt_at"].isoformat(),
        "heartbeat_at": row["heartbeat_at"].isoformat() if row["heartbeat_at"] else None,
    }
    if "observation_outcome" in row:
        outcome = row["observation_outcome"]
        observation = {"outcome": outcome} if outcome else None
        if outcome == "VIDEO_CONFIRMED":
            observation["video_id"] = row["observed_video"]
        result["upload_observation"] = observation
    if stage == X_UPLOAD_STAGE:
        # The operator CLI owns the detailed ledger. Expose only receipt fields used by Queue.
        receipt = row["result"] if isinstance(row["result"], dict) else {}
        post_id = receipt.get("post_id")
        result["result"] = {}
        if row["state"] == JobState.QUEUED and receipt.get("phase", "PREPARED") == "PREPARED" and not receipt.get("inflight"):
            item = (row["payload"] or {}).get("content_item_id")
            run = (row["payload"] or {}).get("run_id")
            if (isinstance(run, str) and run == row["pipeline_id"] and isinstance(item, str)
                    and all(re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", value) for value in (run, item))):
                result["result"]["prepared_item_id"] = item
        if (row["state"] == JobState.COMPLETED and receipt.get("phase") == "POST_CONFIRMED"
                and isinstance(post_id, str) and re.fullmatch(r"[1-9][0-9]{0,18}", post_id)):
            result["result"] = {"phase": "POST_CONFIRMED", "post_id": post_id}
        if receipt.get("inflight") in ("INITIALIZE", "APPEND", "FINALIZE", "POST"):
            result["result"]["inflight"] = receipt["inflight"]
        result["last_error"] = None
    if stage in ("creative.daily.assembly", "creative.plan.script", "creative.daily.script", "creative.daily.comfy", "creative.daily.episode", "creative.daily.replicate", "creative.daily.generate"):
        # The account/entry-specific route rechecks current permissions before serving creative results.
        result["result"] = None
    if stage in ("creative.plan.script", "creative.daily.script", "creative.daily.comfy", "creative.daily.episode", "creative.daily.replicate", "creative.daily.generate"):
        result["last_error"] = None
    if stage in ("creative.studio.muse_mock", "creative.studio.muse"):
        result["result"] = None
        result["last_error"] = None
    return result


@router.get("/queue/jobs")
def list_jobs(engine: EngineDep, state: Annotated[list[JobState] | None, Query()] = None,
              account: Annotated[str | None, Query()] = None,
              limit: Annotated[int, Query(ge=1, le=500)] = 100,
              job_id: Annotated[str | None, Query(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")] = None) -> dict[str, Any]:
    """List recent jobs or look up one exact ID. An account slug is never implied (spec §9A)."""
    observation = YouTubeUploadObservation
    # Latest completed check by start order. An interrupted check has no outcome. The indexed lookup is
    # scoped to the exact attempt and its account, including in the unfiltered multi-account Queue.
    latest = (select(observation.id).join(PublicationAttempt, PublicationAttempt.job_id == observation.job_id)
              .join(Publication, Publication.id == PublicationAttempt.publication_id)
              .where(observation.job_id == Job.id, Publication.account_id == Job.account_id,
                     Job.stage == YOUTUBE_UPLOAD_STAGE, Job.resource_class == "PUB",
                     Job.state == JobState.PUBLISH_STATUS_UNKNOWN.value,
                     PublicationAttempt.state == JobState.PUBLISH_STATUS_UNKNOWN.value, observation.outcome.is_not(None))
              .order_by(observation.id.desc()).limit(1).correlate(Job).scalar_subquery())
    stmt = (select(Job.__table__, observation.outcome.label("observation_outcome"),
                   observation.video_id.label("observed_video")).select_from(Job)
            .outerjoin(observation, observation.id == latest).order_by(Job.created_at.desc()).limit(limit))
    if state:
        stmt = stmt.where(Job.state.in_([s.value for s in state]))
    if job_id is not None:
        stmt = stmt.where(Job.id == job_id)
    with engine.connect() as conn:
        if account is not None:
            account_id = conn.execute(select(Account.id).where(Account.slug == account)).scalar_one_or_none()
            if account_id is None:
                raise HTTPException(status_code=404, detail=f"unknown account: {account}")
            stmt = stmt.where(Job.account_id == account_id)
        rows = conn.execute(stmt).mappings().all()
    return {"jobs": [job_view(r) for r in rows], "pipeline": PIPELINE}


@router.get("/accounts/{slug}/queue/jobs/{job_id}/youtube-transfer")
def saved_transfer(slug: str, job_id: str, engine: EngineDep, settings: SettingsDep, response: Response):
    """Read the parked attempt only. No credential lookup, remote probe, quota booking or new work."""
    response.headers["Cache-Control"] = "private, no-store"
    parked = JobState.PUBLISH_STATUS_UNKNOWN.value
    query = (select(PublicationAttempt.size_bytes, PublicationAttempt.session_uri_sha256.is_not(None).label("pinned"),
                    YouTubeTransfer.acknowledged, YouTubeTransfer.dispatched_end, YouTubeTransfer.stopped)
             .select_from(Job).join(Account, Account.id == Job.account_id)
             .join(PublicationAttempt, PublicationAttempt.job_id == Job.id)
             .join(Publication, Publication.id == PublicationAttempt.publication_id)
             .outerjoin(YouTubeTransfer, YouTubeTransfer.job_id == Job.id)
             .where(Account.slug == slug, Publication.account_id == Account.id, Job.id == job_id,
                    Job.stage == YOUTUBE_UPLOAD_STAGE, Job.resource_class == "PUB",
                    Job.state == parked, PublicationAttempt.state == parked))
    with engine.connect() as conn:
        row = conn.execute(query).one_or_none()
        if row is None:
            raise HTTPException(404, "No matching parked upload")
        cfg = youtube_config(settings.configs_dir)
        quota = bucket_status(conn, cfg, utcnow())
    missing = [k for k in ("channels.list", "videos.insert", "resumable.status", "resumable.chunk")
               if k not in cfg.operations]
    return {"job_id": job_id, "total_bytes": row.size_bytes, "pinned": row.pinned,
            "acknowledged": row.acknowledged, "dispatched_end": row.dispatched_end, "stopped": row.stopped,
            "missing_operations": missing, "quota_day": quota["quota_day"], "time_zone": quota["time_zone"],
            "upload_bucket": quota["buckets"].get("VIDEO_UPLOADS")}


@router.get("/queue/summary")
def summary(q: QueueDep) -> dict[str, Any]:
    return {"counts": q.counts()}


@router.get("/queue/errors")
def recent_errors(engine: EngineDep, limit: Annotated[int, Query(ge=1, le=50)] = 10) -> list[dict[str, Any]]:
    states = [JobState.FAILED.value, JobState.DEAD_LETTER.value, JobState.RETRY_SCHEDULED.value]
    stmt = (select(Job.__table__).where(Job.state.in_(states), Job.last_error.is_not(None))
            .order_by(Job.updated_at.desc()).limit(limit))
    with engine.connect() as conn:
        return [job_view(r) for r in conn.execute(stmt).mappings().all()]


@router.post("/queue/jobs/{job_id}/cancel")
def cancel(job_id: str, q: QueueDep) -> dict[str, Any]:
    try:
        done = q.cancel(job_id, reason="cancelled in the Control Center")
        return {"cancelled": done, "job": q.get(job_id)["state"]}
    except JobNotFound as exc:
        raise HTTPException(status_code=404, detail=f"unknown job {job_id}") from exc
    except InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/queue/jobs/{job_id}/retry")
def retry(job_id: str, q: QueueDep) -> dict[str, Any]:
    try:
        q.requeue(job_id)
        return {"state": q.get(job_id)["state"]}
    except JobNotFound as exc:
        raise HTTPException(status_code=404, detail=f"unknown job {job_id}") from exc
    except InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/queue/diagnostics")
def diagnostic(body: DiagnosticRequest, q: QueueDep) -> dict[str, Any]:
    """Queue a self-test job (the same diag.* stages as `factory queue diag`)."""
    gpu = body.stage == "gpu_hold"
    spec = JobSpec(stage=f"diag.{body.stage}", resource_class=ResourceClass.GPU if gpu else ResourceClass.CPU,
                   payload={"seconds": body.seconds, "error_class": "PERMANENT"}, idempotency_key=new_ulid(),
                   max_attempts=3)
    result = q.enqueue(spec)
    return {"job_id": result.job_id}


@router.get("/workers")
def workers(engine: EngineDep, settings: SettingsDep, response: Response, gpu_only: bool = False) -> dict[str, Any]:
    if gpu_only:
        # A read-only installation snapshot, not an admission check. A local ComfyUI
        # prompt may outlive its worker lease. Never return job or owner details here.
        response.headers["Cache-Control"] = "private, no-store"
        active = select(Job.id).where(Job.resource_class == ResourceClass.GPU, Job.state.in_(ACTIVE))
        pending = select(Job.id).where(Job.stage == comfy_wire.STAGE,
                                       Job.result["phase"].as_string().in_(comfy_wire.GPU_PHASES))
        name = settings.gpu_lock_name
        own = select(GpuLockRecord.state).where(GpuLockRecord.lock_name == name)
        with engine.connect() as conn:
            lock, reserved = conn.execute(select(own.scalar_subquery(), active.exists() | pending.exists())).one()
        return {"gpu_lock_name": name, "gpu_reserved": reserved,
                "gpu_locks": [] if lock is None else [{"lock_name": name, "state": lock}]}

    now = utcnow()
    with engine.connect() as conn:
        live = conn.execute(select(Worker.__table__).where(Worker.state.in_(LIVE_STATES))
                            .order_by(Worker.kind, Worker.started_at)).mappings().all()
        recent = conn.execute(select(Worker.__table__).where(Worker.state.not_in(LIVE_STATES))
                              .order_by(Worker.stopped_at.desc()).limit(12)).mappings().all()

    def view(w: Any) -> dict[str, Any]:
        alive = w["state"] in LIVE_STATES and is_alive(w["pid"], w["process_create_time"])
        heartbeat_age = (now - w["heartbeat_at"]).total_seconds()
        return {
            "worker_uuid": w["worker_uuid"], "kind": w["kind"], "pid": w["pid"], "host": w["host"],
            "state": w["state"] if (alive or w["state"] not in LIVE_STATES) else "OFFLINE",
            "current_job_id": w["current_job_id"],
            "started_at": w["started_at"].isoformat(), "heartbeat_at": w["heartbeat_at"].isoformat(),
            "heartbeat_age_s": round(heartbeat_age, 1),
            "runtime_s": round(((w["stopped_at"] or now) - w["started_at"]).total_seconds(), 1),
            "stopped_at": w["stopped_at"].isoformat() if w["stopped_at"] else None,
            "exit_code": w["exit_code"],
        }

    slots = ([f"CPU{i}" for i in range(settings.cpu_workers)] + [f"NET{i}" for i in range(settings.net_workers)]
             + [f"PUB{i}" for i in range(settings.pub_workers)] + [f"AI{i}" for i in range(settings.ai_workers)])
    locks = [{**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in lock.items()}}
             for lock in gpu_lock_status(engine)]
    return {"live": [view(w) for w in live], "recent": [view(w) for w in recent], "expected_slots": slots,
            "gpu_enabled": settings.gpu_enabled, "gpu_locks": locks, "gpu_lock_name": settings.gpu_lock_name}
