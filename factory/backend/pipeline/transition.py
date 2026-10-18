"""Fenced serial stage transitions for S1 pipeline runs (S1 plan §5.2, §5.3, §15, N3).

A serial stage owns its run through ``pipeline_runs.current_job_id`` plus the job's lease token (the
same fence idea as Discovery's ``jobs/fence.py``: a reclaimed attempt no longer matches). Three moves:

* ``begin``:   QUEUED/RUNNING -> RUNNING, only for the job the run points at, while its lease is held.
               Rowcount 0 means "not mine any more": the handler returns normally and writes nothing.
* ``advance``: one short transaction that re-checks the fence, writes the stage's artifacts, enqueues the
               declared next stage under its plan key and moves ``current_job_id`` to it. A worker that
               dies after this commit but before ``queue.complete`` is harmless: its retry fails the
               fence (the run points at the next job) and returns without writing, so no second job.
* ``fail``:    a domain outcome (bad media, missing source, ...) is a fenced FAILED commit followed by
               a normal return (plan §5.2 "Domain outcomes").
* ``redirect``: a handler-initiated restart (missing ASR_AUDIO -> prepare, GPU -> CPU; plan §5.4, §5.5, G1).
               The work restarts under a FRESH generation: ``retry_generation`` + 1 and the job key of the
               new generation, in the same fenced commit that moves ``current_job_id``, so a terminal job
               key is never reused. The snapshot gets an append-only history entry (asr/snapshot.py).
               ``restart_stage_in`` is the same move without the lease fence, for the person commands
               (retry_run, retry_with_settings; N2, N12) that arrive with the API slice.

``reconcile_serial`` is the maintenance rule of plan §15 widened by N3: a run that is QUEUED or
RUNNING behind a current job that is FAILED, DEAD_LETTER or CANCELLED (or COMPLETED without the run
having moved: STAGE_LOST) is closed as FAILED. The specific outcomes of plan §5.5 / §7.3 (WORKER_STOPPED,
GPU_DISABLED, ASR_STALLED), named by the dead job's ``last_error``, win over the generic code. Each update re-checks the run state, its
``current_job_id`` and the job state it saw, so a run that moved on is never touched.

No filesystem work happens inside any of these transactions.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Engine, and_, exists, insert, select, update
from sqlalchemy.sql.elements import ColumnElement

from factory.backend.asr import snapshot as asr_snapshot
from factory.backend.asr.types import as_utc
from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.jobs.fence import HELD_STATES
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState
from factory.backend.pipeline.stages import StageDef, run_resource_class, stage
from factory.backend.pipeline.stages import est_vram_mb as stage_est_vram_mb

_run = PipelineRun.__table__
_art = Artifact.__table__
_jobs = Job.__table__

SERIAL_STATES = ("QUEUED", "RUNNING")
HELD_JOB_STATES = HELD_STATES          # the same 'job held' meaning as the Discovery fence (jobs/fence.py)
# Plan §15 + N3: the current job's terminal state -> the run's FAILED outcome code.
DEAD_JOB_OUTCOMES = {
    JobState.FAILED.value: "STAGE_FAILED",
    JobState.DEAD_LETTER.value: "STAGE_DEAD_LETTER",
    JobState.CANCELLED.value: "STAGE_CANCELLED",
    JobState.COMPLETED.value: "STAGE_LOST",          # the job finished but the run never moved off it
}

# A dead job names a specific outcome by starting its ``last_error`` with the code (plan §5.5, §7.3). The
# markers are written by recovery / the watchdog / maintenance (S1.2b); reconcile_serial reads them first.
SPECIFIC_JOB_OUTCOMES = frozenset({"WORKER_STOPPED", "GPU_DISABLED", "ASR_STALLED"})
_MARKER_RE = re.compile(r"^([A-Z][A-Z0-9_]*)(?::|$)")


class StageConflict(RuntimeError):
    """The next stage's job key already exists while this run still points at the current job."""


class RedirectLimitExceeded(RuntimeError):
    """The run has already been restarted ``max_redirects`` times (a loop guard, plan G1)."""


def job_outcome_marker(last_error: str | None) -> str | None:
    match = _MARKER_RE.match(last_error or "")
    return match.group(1) if match and match.group(1) in SPECIFIC_JOB_OUTCOMES else None


def _job_held(job_id: str, token: str) -> ColumnElement[bool]:
    return exists().where(_jobs.c.id == job_id, _jobs.c.lease_token == token, _jobs.c.state.in_(HELD_JOB_STATES))


def _owned(run_id: str, job_id: str, token: str, states: Iterable[str]) -> list[ColumnElement[bool]]:
    if not token:
        raise ValueError("the run fence needs the lease token")
    return [_run.c.id == run_id, _run.c.state.in_(tuple(states)), _run.c.current_job_id == job_id,
            _job_held(job_id, token)]


def owns(conn: Connection, *, run_id: str, job_id: str, token: str, states: Iterable[str] = ("RUNNING",)) -> bool:
    """Inside a write transaction: does this attempt still own the run?"""
    return conn.execute(select(_run.c.id).where(*_owned(run_id, job_id, token, states))).first() is not None


def begin(engine: Engine, *, run_id: str, job_id: str, token: str, definition: StageDef,
          now: datetime | None = None) -> dict[str, Any] | None:
    """Plan §5.2 step 1. Returns the run row, or None if this attempt does not own the run."""
    now = now or utcnow()
    with write_transaction(engine) as conn:
        changed = conn.execute(
            update(_run).where(*_owned(run_id, job_id, token, SERIAL_STATES))
            .values(state="RUNNING", stage=definition.run_stage, updated_at=now)).rowcount
        if changed != 1:
            return None
        conn.execute(update(_run).where(_run.c.id == run_id, _run.c.started_at.is_(None)).values(started_at=now))
        return dict(conn.execute(select(_run).where(_run.c.id == run_id)).mappings().one())


def advance(engine: Engine, *, run_id: str, job_id: str, token: str, definition: StageDef,
            artifacts: list[dict[str, Any]], timings: dict[str, float] | None = None,
            also: Callable[[Connection], None] | None = None, est_vram_mb: int | None = None,
            now: datetime | None = None) -> str | None:
    """Plan §5.2 step 5 for a serial stage. Returns the next job id, or None if the fence was lost.
    ``est_vram_mb`` overrides the estimate the next job carries; by default it comes from the run's pinned profile."""
    if definition.next_stage is None:
        raise ValueError(f"{definition.job_stage} has no serial successor")
    successor = stage(definition.next_stage)
    now = now or utcnow()
    with write_transaction(engine) as conn:
        run = conn.execute(select(_run).where(*_owned(run_id, job_id, token, ("RUNNING",)))).mappings().first()
        if run is None:
            return None
        for values in artifacts:
            conn.execute(insert(_art).values(**values))
        if also is not None:
            also(conn)
        generation = run["retry_generation"]
        result = enqueue_in(conn, JobSpec(
            stage=successor.job_stage, resource_class=run_resource_class(successor, run["config_snapshot"]),
            payload={"run_id": run_id, "account_id": run["account_id"], "generation": generation},
            idempotency_key=successor.key(run_id, generation), pipeline_id=run_id, account_id=run["account_id"],
            est_vram_mb=est_vram_mb if est_vram_mb is not None else stage_est_vram_mb(successor, run["config_snapshot"]),
        ), now=now)
        if not result.created:
            # Within one generation a key is used once; reusing it would hand back an old job (plan G1).
            raise StageConflict(f"{successor.job_stage} job for run {run_id} generation {generation} already exists")
        conn.execute(update(_run).where(_run.c.id == run_id).values(
            stage=successor.run_stage, current_job_id=result.job_id,
            stage_timings={**(run["stage_timings"] or {}), **(timings or {})}, updated_at=now))
        return result.job_id


def fail(engine: Engine, *, run_id: str, job_id: str, token: str, code: str, now: datetime | None = None) -> bool:
    """A domain outcome: fenced FAILED commit (plan §5.2). False if this attempt no longer owns the run."""
    now = now or utcnow()
    with write_transaction(engine) as conn:
        return conn.execute(
            update(_run).where(*_owned(run_id, job_id, token, SERIAL_STATES))
            .values(state="FAILED", outcome_code=code[:32], finished_at=now, updated_at=now)).rowcount == 1


def reconcile_serial(engine: Engine, *, now: datetime | None = None) -> list[tuple[str, str]]:
    """Close QUEUED/RUNNING runs whose current job is dead (plan §15 + N3). Idempotent; returns (run, code)."""
    now = now or utcnow()
    closed: list[tuple[str, str]] = []
    with write_transaction(engine) as conn:
        rows = conn.execute(
            select(_run.c.id, _run.c.current_job_id, _jobs.c.state, _jobs.c.last_error)
            .join(_jobs, _jobs.c.id == _run.c.current_job_id)
            .where(_run.c.state.in_(SERIAL_STATES), _jobs.c.state.in_(tuple(DEAD_JOB_OUTCOMES)))
        ).all()
        for run_id, job_id, job_state, last_error in rows:
            code = DEAD_JOB_OUTCOMES[job_state]
            if job_state != JobState.COMPLETED.value:                  # a finished job is STAGE_LOST, whatever it said
                code = job_outcome_marker(last_error) or code
            changed = conn.execute(
                update(_run).where(
                    _run.c.id == run_id, _run.c.state.in_(SERIAL_STATES), _run.c.current_job_id == job_id,
                    exists().where(and_(_jobs.c.id == job_id, _jobs.c.state == job_state)))
                .values(state="FAILED", outcome_code=code, finished_at=now, updated_at=now)).rowcount
            if changed == 1:
                closed.append((run_id, code))
    return closed


def restart_stage_in(conn: Connection, *, run: Mapping[str, Any], target: StageDef, from_stage: str, reason: str,
                     job_id: str | None, repin: dict[str, Any] | None = None, language: Any = asr_snapshot.UNSET,
                     new_state: str | None = None, max_redirects: int | None = None,
                     now: datetime | None = None) -> str:
    """Restart ``target`` for ``run`` under the next generation, inside the caller's write transaction.

    The caller has already established the right to do so (the lease fence for ``redirect``; a person command
    for retry_run later). One move: ``retry_generation`` + 1, the snapshot with its append-only history entry
    (and the re-pin / language override), the ``target`` job under the new generation's key, ``stage`` and
    ``current_job_id``. ``new_state="QUEUED"`` also reopens a FAILED run (outcome and finish time cleared).
    Returns the new job id. Raises StageConflict if the new key exists, RedirectLimitExceeded past the guard.
    ``now`` must be timezone-aware (ValueError otherwise) and is used as UTC.
    """
    now = utcnow() if now is None else as_utc(now)
    snapshot = run["config_snapshot"] or {}
    if max_redirects is not None and asr_snapshot.restart_count(snapshot) >= max_redirects:
        raise RedirectLimitExceeded(f"run {run['id']} was restarted {max_redirects} times already")
    previous, generation = run["retry_generation"], run["retry_generation"] + 1
    new_snapshot = asr_snapshot.apply_restart(
        snapshot, at=now, from_generation=previous, to_generation=generation, from_stage=from_stage,
        to_stage=target.job_stage, reason=reason, job_id=job_id, repin=repin, language=language)
    result = enqueue_in(conn, JobSpec(
        stage=target.job_stage, resource_class=run_resource_class(target, new_snapshot),
        payload={"run_id": run["id"], "account_id": run["account_id"], "generation": generation},
        idempotency_key=target.key(run["id"], generation), pipeline_id=run["id"], account_id=run["account_id"],
        est_vram_mb=stage_est_vram_mb(target, new_snapshot)), now=now)
    if not result.created:
        raise StageConflict(f"{target.job_stage} job for run {run['id']} generation {generation} already exists")
    values: dict[str, Any] = {"retry_generation": generation, "config_snapshot": new_snapshot,
                              "stage": target.run_stage, "current_job_id": result.job_id, "updated_at": now}
    if new_state is not None:
        values["state"] = new_state
        if new_state == "QUEUED":
            values.update(finished_at=None, outcome_code=None)
    conn.execute(update(_run).where(_run.c.id == run["id"]).values(**values))
    return result.job_id


def redirect(engine: Engine, *, run_id: str, job_id: str, token: str, current: StageDef, target: StageDef,
             reason: str, repin: dict[str, Any] | None = None, language: Any = asr_snapshot.UNSET,
             max_redirects: int | None = None, also: Callable[[Connection], None] | None = None,
             now: datetime | None = None) -> str | None:
    """Plan G1: a fenced, generation-changing restart initiated by the running handler. Returns the new job id,
    or None if this attempt no longer owns the run (nothing is written). The old job is left for the runner to
    complete; the run no longer points at it, so reconciliation ignores it. ``now`` must be timezone-aware;
    a naive value is rejected before any transaction opens."""
    now = utcnow() if now is None else as_utc(now)
    with write_transaction(engine) as conn:
        run = conn.execute(select(_run).where(*_owned(run_id, job_id, token, ("RUNNING",)))).mappings().first()
        if run is None:
            return None
        if also is not None:
            also(conn)
        return restart_stage_in(conn, run=run, target=target, from_stage=current.job_stage, reason=reason,
                                job_id=job_id, repin=repin, language=language, max_redirects=max_redirects, now=now)
