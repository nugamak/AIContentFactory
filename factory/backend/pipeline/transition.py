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

``reconcile_serial`` is the maintenance rule of plan §15 widened by N3: a run that is QUEUED or
RUNNING behind a current job that is FAILED, DEAD_LETTER or CANCELLED (or COMPLETED without the run
having moved: STAGE_LOST) is closed as FAILED. Each update re-checks the run state, its
``current_job_id`` and the job state it saw, so a run that moved on is never touched.

No filesystem work happens inside any of these transactions.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Engine, and_, exists, insert, select, update
from sqlalchemy.sql.elements import ColumnElement

from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.jobs.fence import HELD_STATES
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState
from factory.backend.pipeline.stages import StageDef, run_resource_class, stage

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


class StageConflict(RuntimeError):
    """The next stage's job key already exists while this run still points at the current job."""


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
            also: Callable[[Connection], None] | None = None, now: datetime | None = None) -> str | None:
    """Plan §5.2 step 5 for a serial stage. Returns the next job id, or None if the fence was lost."""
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
            select(_run.c.id, _run.c.current_job_id, _jobs.c.state)
            .join(_jobs, _jobs.c.id == _run.c.current_job_id)
            .where(_run.c.state.in_(SERIAL_STATES), _jobs.c.state.in_(tuple(DEAD_JOB_OUTCOMES)))
        ).all()
        for run_id, job_id, job_state in rows:
            code = DEAD_JOB_OUTCOMES[job_state]
            changed = conn.execute(
                update(_run).where(
                    _run.c.id == run_id, _run.c.state.in_(SERIAL_STATES), _run.c.current_job_id == job_id,
                    exists().where(and_(_jobs.c.id == job_id, _jobs.c.state == job_state)))
                .values(state="FAILED", outcome_code=code, finished_at=now, updated_at=now)).rowcount
            if changed == 1:
                closed.append((run_id, code))
    return closed
