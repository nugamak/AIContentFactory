"""Periodic Discovery housekeeping, driven by the supervisor tick (no separate scheduler process).

Every ``maintenance_interval_s`` while the factory runs and the kill switch
is off:

* close runs whose job ended without them (worker stopped on its last try);
* enqueue the retention purge (CPU job) when something is due, at most once
  an hour (idempotency key per hour);
* start today's DAILY profile runs whose time has come;
* S1 housekeeping (pipeline/maintenance.py): the N3 run reconciliation and the staging / orphan /
  attempt-directory sweeps. It never enqueues an S1 job.

A failure here is logged and never stops the supervisor; the S1 part runs even if Discovery's fails.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Engine

from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.discovery import retention
from factory.backend.discovery.config import youtube_config
from factory.backend.discovery.runs import reconcile
from factory.backend.discovery.service import due_scheduled_runs
from factory.backend.jobs.queue import JobQueue, JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.settings import Settings

log = get_logger(__name__)


def run_once(settings: Settings, engine: Engine, now: datetime | None = None) -> dict[str, object]:
    now = now or utcnow()
    with write_transaction(engine) as conn:
        closed = reconcile(conn, now)
    cfg = youtube_config(settings.configs_dir)
    due = retention.due_counts(engine, cfg, now)
    retention_job = None
    if any(due.values()):
        queue = JobQueue(engine, lease_ttl_s=settings.lease_ttl_s, retry_base_s=settings.retry_base_s,
                         retry_cap_s=settings.retry_cap_s)
        hour = now.strftime("%Y-%m-%dT%H")
        retention_job = queue.enqueue(JobSpec(retention.STAGE, ResourceClass.CPU, {"hour": hour}, max_attempts=3,
                                              idempotency_key=f"{retention.STAGE}:{hour}"), now=now).job_id
    started = due_scheduled_runs(engine, settings, now)
    return {"closed_runs": closed, "retention_job": retention_job, "scheduled_runs": started}


@dataclass
class Maintenance:
    settings: Settings
    engine: Engine
    next_at: float = field(default=0.0)

    def tick(self) -> None:
        if time.monotonic() < self.next_at:
            return
        self.next_at = time.monotonic() + self.settings.maintenance_interval_s
        try:
            result = run_once(self.settings, self.engine)
            if result["closed_runs"] or result["retention_job"] or result["scheduled_runs"]:
                log.info("discovery.maintenance", **result)
        except Exception as exc:  # noqa: BLE001 - housekeeping must never take the supervisor down
            log.warning("discovery.maintenance.failed", error=type(exc).__name__)
        try:
            from factory.backend.pipeline import maintenance as pipeline_maintenance

            s1 = pipeline_maintenance.run_once(self.settings, self.engine)
            if s1["closed_runs"] or s1["staging"] or s1["orphans"] or s1["attempt_dirs"]:
                log.info("pipeline.maintenance", **s1)
        except Exception as exc:  # noqa: BLE001 - housekeeping must never take the supervisor down
            log.warning("pipeline.maintenance.failed", error=type(exc).__name__)
