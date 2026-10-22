"""Crash recovery (spec §150, report sections U and AI).

Runs at supervisor start (full) and on every supervisor tick (without the
temp-file sweep):

1. workers whose process is gone (PID + create time) -> DEAD, their leases reclaimed
2. leases whose heartbeat expired -> reclaimed (RETRY_SCHEDULED or DEAD_LETTER)
3. GPU lock registry -> STALE / RECOVERING / AVAILABLE; live hung owners reported
4. at start only: *.tmp files of jobs that are not running any more -> deleted

Artifact hash validation joins in Phase 6 together with the artifacts table.
Publications in PUBLISH_STATUS_UNKNOWN are never resumed here; they wait
for reconciliation (report section AC).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import Engine, select

from factory.backend.core.atomic import TMP_SUFFIX
from factory.backend.core.logging import get_logger
from factory.backend.core.process import is_alive
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ACTIVE
from factory.backend.settings import Settings
from factory.backend.workers import registry
from factory.backend.workers.asr_runtime import worker_stopped_prefixes
from factory.backend.workers.gpu_lock import HungOwner, sweep_gpu_locks
from factory.backend.workers.registry import WorkerState

log = get_logger(__name__)


@dataclass
class RecoveryReport:
    dead_workers: list[str] = field(default_factory=list)
    reclaimed_jobs: list[str] = field(default_factory=list)
    hung_gpu_owners: list[HungOwner] = field(default_factory=list)
    tmp_files_removed: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.dead_workers or self.reclaimed_jobs or self.hung_gpu_owners or self.tmp_files_removed)


def recover(settings: Settings, engine: Engine, *, remove_tmp: bool) -> RecoveryReport:
    report = RecoveryReport()
    queue = JobQueue(engine, lease_ttl_s=settings.lease_ttl_s, retry_base_s=settings.retry_base_s,
                     retry_cap_s=settings.retry_cap_s)

    for worker in registry.live_workers(engine):
        if is_alive(worker["pid"], worker["process_create_time"]):
            continue
        uuid = worker["worker_uuid"]
        registry.mark_finished(engine, uuid, WorkerState.DEAD)
        report.dead_workers.append(uuid)
        reason = f"worker process {worker['pid']} is gone"
        report.reclaimed_jobs += queue.reclaim_owned_by(uuid, reason=reason, stage_prefixes=worker_stopped_prefixes())
        log.warning("recovery.worker_dead", worker=uuid, pid=worker["pid"], kind=worker["kind"])

    report.reclaimed_jobs += queue.reclaim_expired(stage_prefixes=worker_stopped_prefixes())
    report.hung_gpu_owners = sweep_gpu_locks(settings, engine)
    if remove_tmp:
        report.tmp_files_removed = remove_orphan_tmp_files(settings, engine)
    if report.changed:
        log.info("recovery.done", dead_workers=len(report.dead_workers), reclaimed=len(report.reclaimed_jobs),
                 hung_gpu_owners=len(report.hung_gpu_owners), tmp_removed=report.tmp_files_removed)
    return report


def remove_orphan_tmp_files(settings: Settings, engine: Engine) -> int:
    """Delete half-written *.tmp files, except inside folders of jobs that still run."""
    temp_dir = settings.temp_dir
    if not temp_dir.is_dir():
        return 0
    with engine.connect() as conn:
        active = set(conn.execute(
            select(Job.id).where(Job.state.in_([s.value for s in ACTIVE]))
        ).scalars())
    removed = 0
    for path in temp_dir.rglob(f"*{TMP_SUFFIX}"):
        if not path.is_file():
            continue
        top = path.relative_to(temp_dir).parts[0]
        if top in active:
            continue
        try:
            path.unlink()
            removed += 1
        except OSError as exc:
            log.warning("recovery.tmp_remove_failed", path=str(path), error=str(exc))
    return removed
