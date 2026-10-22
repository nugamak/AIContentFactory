"""The ASR progress / deadline watchdog (S1 plan §7.3, G7). Supervisor side; no ASR import.

Two phases, so a stale observation can never act:

1. ``observe`` lists RUNNING jobs of watched stages whose worker row still names them, and judges each
   one's progress (``progress.judge``). It changes nothing.
2. ``confirm_and_terminate`` re-reads EVERYTHING for one candidate and acts only if all of it still holds:

   * the job is still RUNNING, with the same lease token and lease owner;
   * ``workers.current_job_id`` still names the job, and the worker's PID + create time are the observed ones
     and that process is alive (a PID reused by another process has another create time);
   * the run has not moved on (its current job is this job and it is QUEUED / RUNNING);
   * the progress of THIS execution is stale (fresh judgement, fresh clock).

   Then it terminates the process tree (the supervisor's Job Object, or ``kill_tree`` which re-checks the
   identity itself) and makes the fenced TRANSIENT failure ``ASR_STALLED: ...`` through the job's lease token.
   If the worker committed and completed meanwhile, the fenced failure raises ``LeaseLost`` and nothing is
   overwritten; if the run advanced during the kill, the job is left to the ordinary dead-worker reclaim.

No transaction is open while a process is killed, and no sleep makes anything correct: every decision is a
fresh read of the database and of the OS process identity.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select

from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.core.process import CREATE_TIME_TOLERANCE_S, is_alive, wait_gone
from factory.backend.database.models import Job, PipelineRun, Worker
from factory.backend.jobs.queue import JobQueue, Lease, LeaseLost
from factory.backend.jobs.states import ErrorClass, JobState
from factory.backend.settings import Settings
from factory.backend.workers import progress as progress_mod
from factory.backend.workers.asr_runtime import ASR_STALLED, WATCHED_STAGES, marker
from factory.backend.workers.registry import LIVE_STATES

log = get_logger(__name__)

_jobs = Job.__table__
_workers = Worker.__table__
_runs = PipelineRun.__table__
RUN_OPEN_STATES = ("QUEUED", "RUNNING")
TERMINATE_CONFIRM_S = 10.0                   # bound on confirming that the killed worker process is really gone

TERMINATED = "TERMINATED"                    # killed and the job failed (fenced) with ASR_STALLED
SKIPPED = "SKIPPED"                          # something no longer holds: nothing was done
LEASE_LOST = "LEASE_LOST"                    # killed, but the job was no longer ours to fail (nothing overwritten)
TERMINATE_FAILED = "TERMINATE_FAILED"        # the process is still alive after the kill attempt
RUN_ADVANCED = "RUN_ADVANCED"                # killed, but the run committed meanwhile: the job is left to reclaim

Terminate = Callable[[int, float], bool]


@dataclass(frozen=True)
class Candidate:
    job_id: str
    lease_token: str
    worker_uuid: str
    pid: int
    create_time: float
    stage: str
    reason: str                              # progress.STALL_LIMIT | DEADLINE | NO_PROGRESS_INFO


@dataclass(frozen=True)
class Outcome:
    action: str
    detail: str
    job_id: str
    new_state: str | None = None


def _rows(engine: Engine, job_id: str | None = None):
    stmt = (select(_jobs, _workers.c.pid, _workers.c.process_create_time)
            .join(_workers, _workers.c.worker_uuid == _jobs.c.lease_owner)
            .where(_jobs.c.state == JobState.RUNNING.value, _jobs.c.stage.in_(sorted(WATCHED_STAGES)),
                   _workers.c.current_job_id == _jobs.c.id, _workers.c.state.in_(LIVE_STATES))
            .order_by(_jobs.c.id))
    if job_id is not None:
        stmt = stmt.where(_jobs.c.id == job_id)
    with engine.connect() as conn:
        return conn.execute(stmt).mappings().all()


def _execution(row) -> progress_mod.Execution:
    return progress_mod.Execution(row["id"], row["lease_token"], row["lease_owner"], row["pid"],
                                  float(row["process_create_time"]))


def _verdict(settings: Settings, row, now: datetime) -> progress_mod.Verdict:
    execution = _execution(row)
    found = progress_mod.read_progress(progress_mod.progress_path(settings, row["id"], row["lease_token"]))
    return progress_mod.judge(found, execution, job_started_at=row["started_at"], now=now,
                              stall_s=settings.asr_stall_s, startup_grace_s=settings.asr_startup_grace_s,
                              deadline_cap_s=settings.asr_deadline_cap_s)


def observe(engine: Engine, settings: Settings, *, now: datetime | None = None) -> list[Candidate]:
    """Stalled-looking executions. Read-only; acting on one requires ``confirm_and_terminate``."""
    now = now or utcnow()
    found: list[Candidate] = []
    for row in _rows(engine):
        verdict = _verdict(settings, row, now)
        if verdict.stalled and verdict.reason and row["lease_token"]:
            found.append(Candidate(row["id"], row["lease_token"], row["lease_owner"], row["pid"],
                                   float(row["process_create_time"]), row["stage"], verdict.reason))
    return found


def _run_moved_on(engine: Engine, row) -> bool:
    """True when the run that owns this job no longer waits for it (its stage already committed or ended)."""
    run_id = row["pipeline_id"]
    if run_id is None:
        return False
    with engine.connect() as conn:
        run = conn.execute(select(_runs.c.current_job_id, _runs.c.state).where(_runs.c.id == run_id)).first()
    return run is not None and (run.current_job_id != row["id"] or run.state not in RUN_OPEN_STATES)


def confirm_and_terminate(engine: Engine, settings: Settings, candidate: Candidate, terminate: Terminate, *,
                          clock: Callable[[], datetime] = utcnow, confirm_s: float = TERMINATE_CONFIRM_S) -> Outcome:
    jid = candidate.job_id
    rows = _rows(engine, jid)
    if not rows:
        return Outcome(SKIPPED, "the job is no longer RUNNING in a live worker", jid)
    row = rows[0]
    if (row["lease_token"] != candidate.lease_token or row["lease_owner"] != candidate.worker_uuid
            or row["pid"] != candidate.pid
            or abs(float(row["process_create_time"]) - candidate.create_time) > CREATE_TIME_TOLERANCE_S):
        return Outcome(SKIPPED, "another execution holds the job now", jid)
    if _run_moved_on(engine, row):
        return Outcome(SKIPPED, "the run has already moved on", jid)
    verdict = _verdict(settings, row, clock())
    if not verdict.stalled:
        return Outcome(SKIPPED, "progress is not stale", jid)
    if not is_alive(candidate.pid, candidate.create_time):
        return Outcome(SKIPPED, "the worker process is already gone", jid)

    log.error("watchdog.terminating", job=jid, worker=candidate.worker_uuid, pid=candidate.pid, reason=verdict.reason)
    terminate(candidate.pid, candidate.create_time)
    if not wait_gone(candidate.pid, candidate.create_time, timeout_s=confirm_s):
        return Outcome(TERMINATE_FAILED, "the worker process survived the kill", jid)

    if _run_moved_on(engine, row):
        return Outcome(RUN_ADVANCED, "the run committed before the kill; the job is left to the dead-worker reclaim",
                       jid)
    last = verdict.last_progress_at.isoformat() if verdict.last_progress_at else "none"
    lease = Lease(job_id=jid, token=candidate.lease_token, worker_uuid=candidate.worker_uuid, stage=row["stage"],
                  resource_class=row["resource_class"], payload=row["payload"], attempt=row["attempts"],
                  max_attempts=row["max_attempts"], expires_at=row["lease_expires_at"], est_vram_mb=row["est_vram_mb"])
    queue = JobQueue(engine, lease_ttl_s=settings.lease_ttl_s, retry_base_s=settings.retry_base_s,
                     retry_cap_s=settings.retry_cap_s)
    try:
        state = queue.fail(lease, marker(ASR_STALLED, f"{verdict.reason}; basis {verdict.basis}; last progress {last}"),
                           error_class=ErrorClass.TRANSIENT)
    except LeaseLost:
        return Outcome(LEASE_LOST, "the job was no longer held by the killed execution", jid)
    return Outcome(TERMINATED, verdict.reason or "", jid, state.value)


class AsrWatchdog:
    """One supervisor tick: observe, then confirm each candidate before it acts."""

    def __init__(self, engine: Engine, settings: Settings, terminate: Terminate, *,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.engine, self.settings, self.terminate, self.clock = engine, settings, terminate, clock

    def tick(self) -> list[Outcome]:
        outcomes: list[Outcome] = []
        for candidate in observe(self.engine, self.settings, now=self.clock()):
            try:
                outcomes.append(confirm_and_terminate(self.engine, self.settings, candidate, self.terminate,
                                                      clock=self.clock))
            except Exception as exc:  # noqa: BLE001 - one bad candidate never stops the supervisor tick
                log.warning("watchdog.failed", job=candidate.job_id, error=type(exc).__name__)
        return outcomes
