"""System status, telemetry, kill switch, doctor, settings, logs (spec §148, §151)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, func, select, text

from factory import __version__
from factory.backend.api import deps
from factory.backend.core.ids import utcnow
from factory.backend.database.models import Job
from factory.backend.jobs.control import get_kill_switch, set_kill_switch
from factory.backend.jobs.states import ACTIVE, LEASABLE, JobState
from factory.backend.services.integrations_service import credential_store
from factory.backend.services.logs_service import recent_logs
from factory.backend.services.telemetry import Telemetry
from factory.backend.settings import Settings
from factory.backend.workers.gpu_lock import gpu_lock_status
from factory.backend.workers.registry import live_workers

router = APIRouter(prefix="/api", tags=["system"])

EngineDep = Annotated[Engine, Depends(deps.engine)]
SettingsDep = Annotated[Settings, Depends(deps.settings)]


class KillSwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engaged: bool
    reason: str | None = Field(default=None, max_length=200)
    cancel_active: bool = False


@router.get("/health")
def health(engine: EngineDep) -> dict[str, Any]:
    with engine.connect() as conn:
        db_ok = conn.execute(text("select 1")).scalar() == 1
    return {"status": "ok" if db_ok else "degraded", "version": __version__, "database": db_ok}


@router.get("/system/telemetry")
def telemetry(t: Annotated[Telemetry, Depends(deps.telemetry)]) -> dict[str, Any]:
    return t.snapshot()


@router.get("/system/status")
def status(engine: EngineDep, settings: SettingsDep, t: Annotated[Telemetry, Depends(deps.telemetry)]) -> dict[str, Any]:
    now = utcnow()
    with engine.connect() as conn:
        counts = dict(conn.execute(select(Job.state, func.count()).group_by(Job.state)).all())
    workers = live_workers(engine)
    fresh_after = now - timedelta(seconds=max(3 * settings.heartbeat_s, 15))
    beating = [w for w in workers if w["heartbeat_at"] >= fresh_after]
    switch = get_kill_switch(engine)
    locks = gpu_lock_status(engine)
    disk = t.snapshot()["disk"]

    active = sum(counts.get(s.value, 0) for s in ACTIVE)
    waiting = sum(counts.get(s.value, 0) for s in LEASABLE)
    dead = counts.get(JobState.DEAD_LETTER.value, 0)
    failed = counts.get(JobState.FAILED.value, 0)

    notices: list[dict[str, str]] = []
    if switch.get("engaged"):
        notices.append({"code": "KILL_SWITCH", "level": "danger", "params": {},
                        "title": "Kill switch engaged", "detail": "No new jobs start until you release it."})
    if disk["state"] != "OK":
        notices.append({"code": f"DISK_{disk['state']}", "params": {"gb": disk["free_gb"]},
                        "level": "danger" if disk["state"] == "CRITICAL" else "warning",
                        "title": f"Disk {disk['state'].lower()}", "detail": f"{disk['free_gb']} GB free"})
    if dead:
        notices.append({"code": "DEAD_LETTER", "params": {"n": dead}, "level": "warning",
                        "title": f"{dead} job(s) in dead letter",
                        "detail": "Retries are exhausted. Open the queue to retry or discard."})
    if any(lock["state"] == "STALE" for lock in locks):
        notices.append({"code": "GPU_STALE", "params": {}, "level": "warning", "title": "GPU lock is stale",
                        "detail": "Run `factory recover`."})
    if not beating:
        notices.append({"code": "SUPERVISOR_OFF", "params": {}, "level": "info", "title": "Supervisor is not running",
                        "detail": "Start it with `factory supervise` to process jobs."})

    if switch.get("engaged"):
        overall = "STOPPED"
    elif disk["state"] == "CRITICAL":
        overall = "DEGRADED"
    elif beating:
        overall = "RUNNING"
    else:
        overall = "IDLE"
    return {
        "version": __version__,
        "overall": overall,
        "kill_switch": switch,
        "supervisor_running": bool(beating),
        "workers_live": len(beating),
        "jobs": {"active": active, "waiting": waiting, "dead_letter": dead, "failed": failed,
                 "completed": counts.get(JobState.COMPLETED.value, 0), "by_state": counts},
        "notices": notices,
        "checked_at": now.isoformat(),
    }


@router.post("/system/kill-switch")
def kill_switch(body: KillSwitchRequest, engine: EngineDep) -> dict[str, Any]:
    set_kill_switch(engine, body.engaged, actor="ui", reason=body.reason, cancel_active=body.cancel_active)
    return get_kill_switch(engine)


@router.get("/system/doctor")
def doctor(settings: SettingsDep) -> dict[str, Any]:
    from factory.backend.doctor import Doctor, as_dicts, summarize

    checks = Doctor(settings, quick=True).run_all()
    return {"checks": as_dicts(checks), "summary": summarize(checks)}


@router.get("/system/settings")
def settings_view(settings: SettingsDep) -> dict[str, Any]:
    """Read-only. Settings come from .env / FACTORY_* variables; none of them are secrets."""
    s = settings
    return {
        "paths": {"project_root": str(s.project_root), "data_dir": str(s.data_dir), "configs_dir": str(s.configs_dir),
                  "database": str(s.db_path), "logs": str(s.logs_dir),
                  "ffmpeg_dir": str(s.ffmpeg_dir) if s.ffmpeg_dir else None},
        "server": {"host": s.host, "port": s.port, "ui_dev_port": s.ui_dev_port, "log_level": s.log_level},
        "workers": {"cpu": s.cpu_workers, "net": s.net_workers, "pub": s.pub_workers, "ai": s.ai_workers,
                    "gpu_enabled": s.gpu_enabled, "max_cores": s.worker_max_cores},
        "queue": {"lease_ttl_s": s.lease_ttl_s, "heartbeat_s": s.heartbeat_s, "retry_base_s": s.retry_base_s,
                  "retry_cap_s": s.retry_cap_s, "shutdown_grace_s": s.shutdown_grace_s},
        "gpu": {"lock_name": s.gpu_lock_name, "vram_margin_mb": s.gpu_vram_margin_mb,
                "cooldown_s": s.gpu_cooldown_s, "stale_s": s.gpu_stale_s},
        "disk": {"warning_gb": s.disk_warning_gb, "critical_gb": s.disk_critical_gb},
    }


@router.get("/system/security")
def security(settings: SettingsDep) -> dict[str, Any]:
    return {
        "bind_host": settings.host,
        "loopback_only": True,   # enforced by Settings._loopback_only
        "csrf_header": "X-Factory-Request",
        "credential_store": credential_store(),
        "secrets_in_frontend": False,
        "unknown_rights_auto_publish": False,   # AN-5, enforced by RightsSection
    }


@router.get("/logs")
def logs(settings: SettingsDep, limit: Annotated[int, Query(ge=1, le=500)] = 200,
         level: Annotated[str | None, Query(pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")] = None
         ) -> list[dict[str, Any]]:
    return recent_logs(settings.logs_dir, limit=limit, level=level)
