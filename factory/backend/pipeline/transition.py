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
               (retry_run, retry_with_settings; N2, N12) that arrive with the API slice. It refuses a run that
               already has ContentItems (ItemsExist): they are created once per run (S1.3-C-ITEMS).
* ``fan_out``: the end of the serial chain (S1.3-C-FANOUT). One fenced transaction creates the run's ContentItems,
               one job of the declared fan-out stage per item (its ``preview_job_id``), ``ranking_used`` and the
               rank provenance in ``checkpoint["rank"]``, and leaves the run at the fan-out stage with NO current job;
               from then on the items own the work. A retry cannot fan out twice: the run no longer points at it.

``reconcile_serial`` is the maintenance rule of plan §15 widened by N3: a run that is QUEUED or
RUNNING behind a current job that is FAILED, DEAD_LETTER or CANCELLED (or COMPLETED without the run
having moved: STAGE_LOST) is closed as FAILED. The specific outcomes of plan §5.5 / §7.3 (WORKER_STOPPED,
GPU_DISABLED, ASR_STALLED), named by the dead job's ``last_error``, win over the generic code. Each update re-checks the run state, its
``current_job_id`` and the job state it saw, so a run that moved on is never touched.

``reconcile_fanout`` is its counterpart for a run in fan-out (S1.3-C-RECONCILE): an open item whose current job is
dead is FAILED, and a run whose items have all FAILED is closed FAILED (STAGE_CANCELLED or PREVIEWS_FAILED); a run
whose items are all settled with at least one READY moves on to QUALITY_CHECKS without a job (S1.4-FANIN). It never
makes an item READY or a run COMPLETED. Only the fan-out writes ``checkpoint``, and only its ``rank`` key; no other
move here touches it.

``begin_preview`` / ``commit_preview`` are the per-item moves of the fan-out stage (S1.4-FENCE): with no current job,
the item is the owner (its ``preview_job_id`` and ``preview_generation``, the run in fan-out, the job's lease). The
commit inserts the preview row and sets the item READY in one fenced transaction.

No filesystem work happens inside any of these transactions.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Engine, and_, exists, insert, select, update
from sqlalchemy.sql.elements import ColumnElement

from factory.backend.asr import snapshot as asr_snapshot
from factory.backend.asr.types import as_utc
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, Job, PipelineRun
from factory.backend.jobs.fence import HELD_STATES
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState
from factory.backend.pipeline.stages import DETERMINISTIC_CHAIN, StageDef, run_resource_class, stage
from factory.backend.pipeline.stages import est_vram_mb as stage_est_vram_mb

log = get_logger(__name__)
_run = PipelineRun.__table__
_art = Artifact.__table__
_jobs = Job.__table__
_items = ContentItem.__table__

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

# S1.3-C-FANOUT: what the caller supplies per ContentItem; the fan-out sets the run, rights and lifecycle columns.
ITEM_SEED_FIELDS = frozenset({"rank", "pool_candidate_id", "source_start_us", "source_end_us", "transcript_artifact_id",
                              "label", "reasons", "order_value", "selection_source", "framing_policy",
                              "caption_preset_ref"})
RANKINGS = ("DETERMINISTIC", "AI")            # pipeline_runs.ranking_used = content_items.selection_source
RANK_CHECKPOINT = "rank"                      # the checkpoint key of the rank provenance (S1.3-RANK-PROVENANCE)
# S1.3-C-RECONCILE: the run stage of fan-out children (PREPARING_PREVIEWS), where a run has no current job.
FANOUT_RUN_STAGES = tuple(sorted({stage(d.fan_out).run_stage for d in DETERMINISTIC_CHAIN if d.fan_out}))
OPEN_ITEM_STATES = ("PENDING", "RENDERING")
# An item's current job in one of these states will never move the item (COMPLETED: it finished without doing so).
DEAD_ITEM_JOB_STATES = (JobState.FAILED.value, JobState.DEAD_LETTER.value, JobState.CANCELLED.value,
                        JobState.COMPLETED.value)
PREVIEWS_FAILED = "PREVIEWS_FAILED"
# S1.5-START: the stage a fan-out child names as its ``next_stage`` takes the run once every item is settled.
FAN_IN_SUCCESSOR = stage(stage(next(d for d in DETERMINISTIC_CHAIN if d.fan_out).fan_out).next_stage or "")
FAN_IN_RUN_STAGE = FAN_IN_SUCCESSOR.run_stage   # QUALITY_CHECKS
QUALITY_CHECKS_FAILED = "QUALITY_CHECKS_FAILED"
QA_TERMINAL_STATES = ("PASS", "FAIL", "ERROR")


class StageConflict(RuntimeError):
    """The next stage's job key already exists while this run still points at the current job."""


class RedirectLimitExceeded(RuntimeError):
    """The run has already been restarted ``max_redirects`` times (a loop guard, plan G1)."""


class ItemsExist(RuntimeError):
    """The run already has its ContentItems (or a recorded ranking): they are created once per run (S1.3-C-ITEMS)."""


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


def _has_items(conn: Connection, run_id: str) -> bool:
    return conn.execute(select(_items.c.id).where(_items.c.pipeline_run_id == run_id).limit(1)).first() is not None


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


def _checked_seeds(items: Sequence[Mapping[str, Any]], ranking: str) -> list[dict[str, Any]]:
    """S1.3-C-FANOUT: exactly the seed fields, ranks 1..n in order, a SOURCE span, distinct candidates, the run's
    ranking. A ValueError is a caller error, never a domain outcome."""
    if ranking not in RANKINGS:
        raise ValueError(f"unknown ranking {ranking!r}")
    seeds = [dict(item) for item in items]
    if not seeds:
        raise ValueError("a fan-out needs at least one item")        # never a zero-item fan-out (S1.3-CANDIDATE-COUNT)
    for number, seed in enumerate(seeds, start=1):
        if set(seed) != ITEM_SEED_FIELDS:
            raise ValueError(f"item {number}: the fields must be exactly {sorted(ITEM_SEED_FIELDS)}")
        if type(seed["rank"]) is not int or seed["rank"] != number:
            raise ValueError("the item ranks must be exactly 1..n in order")
        start, end = seed["source_start_us"], seed["source_end_us"]
        if not (type(start) is int and type(end) is int and 0 <= start < end):
            raise ValueError(f"item {number}: not a SOURCE span")
        if seed["selection_source"] != ranking:
            raise ValueError(f"item {number}: the selection source is not the run's ranking")
    candidates = [seed["pool_candidate_id"] for seed in seeds]
    if len(set(candidates)) != len(candidates) or not all(isinstance(c, str) and 0 < len(c) <= 32 for c in candidates):
        raise ValueError("the candidate ids must be distinct strings of at most 32 characters")
    return seeds


def fan_out(engine: Engine, *, run_id: str, job_id: str, token: str, definition: StageDef,
            items: Sequence[Mapping[str, Any]], ranking: str, provenance: Mapping[str, Any],
            requires: Callable[[Connection], None] | None = None, timings: dict[str, float] | None = None,
            now: datetime | None = None) -> list[tuple[str, str]] | None:
    """S1.3-C-FANOUT for a stage that declares ``fan_out``: ONE fenced transaction inserts the run's ContentItems in
    rank order, enqueues one job of the fan-out stage per item (recorded as the item's ``preview_job_id``), sets
    ``ranking_used`` and ``checkpoint["rank"]`` and leaves the run at the fan-out stage with no current job.
    ``requires`` is the caller's own check inside the transaction (G4). Returns [(item id, job id)] in rank order, or
    None if this attempt no longer owns the run (nothing is written). Raises ItemsExist if the run already ranked and
    StageConflict if a child key exists; anything raised rolls all of it back."""
    if definition.fan_out is None:
        raise ValueError(f"{definition.job_stage} has no fan-out stage")
    child = stage(definition.fan_out)
    seeds = _checked_seeds(items, ranking)
    now = now or utcnow()
    with write_transaction(engine) as conn:
        run = conn.execute(select(_run).where(*_owned(run_id, job_id, token, ("RUNNING",)))).mappings().first()
        if run is None:
            return None
        checkpoint = run["checkpoint"] or {}
        if run["ranking_used"] is not None or RANK_CHECKPOINT in checkpoint or _has_items(conn, run_id):
            raise ItemsExist(f"run {run_id} already has its ContentItems")
        if len(seeds) > run["requested_candidates"]:
            raise ValueError(f"{len(seeds)} items for a run that asked for {run['requested_candidates']}")
        if requires is not None:
            requires(conn)
        account_id, snapshot = run["account_id"], run["config_snapshot"]
        item_ids = [new_ulid() for _ in seeds]
        for item_id, seed in zip(item_ids, seeds, strict=True):
            conn.execute(insert(_items).values(
                **seed, id=item_id, account_id=account_id, pipeline_run_id=run_id, review_state="NEW",
                preview_state="PENDING", preview_generation=0, suggestion_qa_state="PENDING", suggestion_qa_findings=[],
                rights_class_snapshot=run["rights_class_snapshot"],
                rights_version_snapshot=run["rights_version_snapshot"], created_at=now, updated_at=now, version=1))
        children: list[tuple[str, str]] = []
        for item_id in item_ids:
            result = enqueue_in(conn, JobSpec(
                stage=child.job_stage, resource_class=run_resource_class(child, snapshot),
                payload={"run_id": run_id, "account_id": account_id, "content_item_id": item_id, "generation": 0},
                idempotency_key=child.key(item_id, 0), pipeline_id=run_id, account_id=account_id,
                est_vram_mb=stage_est_vram_mb(child, snapshot)), now=now)
            if not result.created:
                raise StageConflict(f"{child.job_stage} job for item {item_id} generation 0 already exists")
            conn.execute(update(_items).where(_items.c.id == item_id).values(preview_job_id=result.job_id))
            children.append((item_id, result.job_id))
        conn.execute(update(_run).where(_run.c.id == run_id).values(
            stage=child.run_stage, current_job_id=None, ranking_used=ranking,
            checkpoint={**checkpoint, RANK_CHECKPOINT: dict(provenance)},
            stage_timings={**(run["stage_timings"] or {}), **(timings or {})}, updated_at=now))
        return children


def _preview_owned(*, run_id: str, account_id: str, item_id: str, generation: int, job_id: str, token: str,
                   definition: StageDef, states: Iterable[str]) -> list[ColumnElement[bool]]:
    """S1.4-FENCE: the item of the payload, still this job's in this generation, its run in fan-out, the lease held."""
    if not token:
        raise ValueError("the item fence needs the lease token")
    return [_items.c.id == item_id, _items.c.pipeline_run_id == run_id, _items.c.account_id == account_id,
            _items.c.preview_job_id == job_id, _items.c.preview_generation == generation,
            _items.c.preview_state.in_(tuple(states)),
            exists().where(_run.c.id == run_id, _run.c.account_id == account_id, _run.c.state == "RUNNING",
                           _run.c.stage == definition.run_stage, _run.c.current_job_id.is_(None)),
            _job_held(job_id, token)]


def owns_preview(conn: Connection, *, run_id: str, account_id: str, item_id: str, generation: int, job_id: str,
                 token: str, definition: StageDef) -> bool:
    """Inside a write transaction: does this attempt still own the item (RENDERING)?"""
    return conn.execute(select(_items.c.id).where(*_preview_owned(
        run_id=run_id, account_id=account_id, item_id=item_id, generation=generation, job_id=job_id, token=token,
        definition=definition, states=("RENDERING",)))).first() is not None


def begin_preview(engine: Engine, *, run_id: str, account_id: str, item_id: str, generation: int, job_id: str,
                  token: str, definition: StageDef, now: datetime | None = None) -> dict[str, Any] | None:
    """S1.4-FENCE: PENDING / RENDERING -> RENDERING for exactly the payload's item. Returns {"item", "run"}, or None if
    this attempt does not own the item (nothing is written)."""
    now = now or utcnow()
    with write_transaction(engine) as conn:
        changed = conn.execute(update(_items).where(*_preview_owned(
            run_id=run_id, account_id=account_id, item_id=item_id, generation=generation, job_id=job_id, token=token,
            definition=definition, states=OPEN_ITEM_STATES)).values(preview_state="RENDERING", updated_at=now)).rowcount
        if changed != 1:
            return None
        item = dict(conn.execute(select(_items).where(_items.c.id == item_id)).mappings().one())
        run = dict(conn.execute(select(_run).where(_run.c.id == run_id)).mappings().one())
        return {"item": item, "run": run}


def commit_preview(engine: Engine, *, run_id: str, account_id: str, item_id: str, generation: int, job_id: str,
                   token: str, definition: StageDef, artifact: Mapping[str, Any] | None = None,
                   reused_artifact_id: str | None = None, requires: Callable[[Connection], None] | None = None,
                   now: datetime | None = None) -> bool:
    """S1.4-FENCE / S1.4-COMMIT: ONE fenced transaction inserts the new preview row (or names the reused one) and sets
    the item READY. ``requires`` is the caller's G4 check. False if this attempt no longer owns the item (nothing is
    written); anything raised rolls all of it back."""
    if (artifact is None) == (reused_artifact_id is None):
        raise ValueError("a preview commit names exactly one artifact: a new row or a reused one")
    now = now or utcnow()
    with write_transaction(engine) as conn:
        if not owns_preview(conn, run_id=run_id, account_id=account_id, item_id=item_id, generation=generation,
                            job_id=job_id, token=token, definition=definition):
            return False
        if requires is not None:
            requires(conn)
        if artifact is not None:
            conn.execute(insert(_art).values(**artifact))
        artifact_id = artifact["id"] if artifact is not None else reused_artifact_id
        conn.execute(update(_items).where(_items.c.id == item_id).values(
            preview_state="READY", suggestion_preview_artifact_id=artifact_id, updated_at=now))
        return True


def fail(engine: Engine, *, run_id: str, job_id: str, token: str, code: str, now: datetime | None = None) -> bool:
    """A domain outcome: fenced FAILED commit (plan §5.2). False if this attempt no longer owns the run."""
    now = now or utcnow()
    with write_transaction(engine) as conn:
        return conn.execute(
            update(_run).where(*_owned(run_id, job_id, token, SERIAL_STATES))
            .values(state="FAILED", outcome_code=code[:32], finished_at=now, updated_at=now)).rowcount == 1


def record_quality(engine: Engine, *, run_id: str, job_id: str, token: str, item_id: str, preview_artifact_id: str,
                   state: str, findings: list[dict[str, Any]], now: datetime | None = None) -> bool:
    """S1.5-COMMIT: one item's QA result, under the run fence, for the item still READY with the same preview. False if
    this attempt no longer owns the run (nothing is written). An item that changed is a contract violation (raises)."""
    if state not in QA_TERMINAL_STATES:
        raise ValueError(f"not a QA result: {state!r}")
    now = now or utcnow()
    with write_transaction(engine) as conn:
        if not owns(conn, run_id=run_id, job_id=job_id, token=token):
            return False
        changed = conn.execute(update(_items).where(
            _items.c.id == item_id, _items.c.pipeline_run_id == run_id, _items.c.preview_state == "READY",
            _items.c.suggestion_preview_artifact_id == preview_artifact_id)
            .values(suggestion_qa_state=state, suggestion_qa_findings=findings, updated_at=now)).rowcount
        if changed != 1:
            raise RuntimeError(f"item {item_id} is no longer READY with preview {preview_artifact_id}")
        return True


def finish_quality(engine: Engine, *, run_id: str, job_id: str, token: str,
                   requires: Callable[[Connection, list[dict[str, Any]]], None] | None = None,
                   timings: dict[str, float] | None = None, now: datetime | None = None) -> str | None:
    """S1.5-COMMIT: close the run after its QA, under the run fence. At least one READY item with PASS -> COMPLETED;
    none -> FAILED QUALITY_CHECKS_FAILED. ``requires(conn, ready_items)`` is the caller's check that every READY item
    carries a current result. Returns the run's new state, or None if this attempt no longer owns the run."""
    now = now or utcnow()
    with write_transaction(engine) as conn:
        run = conn.execute(select(_run).where(*_owned(run_id, job_id, token, ("RUNNING",)))).mappings().first()
        if run is None:
            return None
        ready = [dict(r) for r in conn.execute(select(_items).where(
            _items.c.pipeline_run_id == run_id, _items.c.preview_state == "READY").order_by(_items.c.rank)).mappings()]
        if not ready:
            raise RuntimeError(f"run {run_id} reached its quality checks without a READY item")
        if any(item["suggestion_qa_state"] not in QA_TERMINAL_STATES for item in ready):
            raise RuntimeError(f"run {run_id} has a READY item without a QA result")
        if requires is not None:
            requires(conn, ready)
        passed = any(item["suggestion_qa_state"] == "PASS" for item in ready)
        values: dict[str, Any] = {"state": "COMPLETED" if passed else "FAILED", "finished_at": now, "updated_at": now,
                                  "stage_timings": {**(run["stage_timings"] or {}), **(timings or {})}}
        if not passed:
            values["outcome_code"] = QUALITY_CHECKS_FAILED
        conn.execute(update(_run).where(_run.c.id == run_id).values(**values))
        if passed and run["created_by"] == "policy:permitted-original":
            from factory.backend.discovery.production import schedule
            schedule(conn, run, now)
        return values["state"]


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


def reconcile_fanout(engine: Engine, *, now: datetime | None = None) -> dict[str, list[Any]]:
    """S1.3-C-RECONCILE for runs RUNNING at a fan-out stage with no current job. An item still PENDING / RENDERING whose
    current job is dead (FAILED, DEAD_LETTER, CANCELLED, or COMPLETED without moving it) becomes FAILED; a run whose
    items have all FAILED is closed FAILED: STAGE_CANCELLED if every item's job was CANCELLED, else PREVIEWS_FAILED.
    S1.4-FANIN / S1.5-START: a run whose items are all settled with at least one READY moves to QUALITY_CHECKS with its
    one ``s1.quality`` job as the current job (a run S1.4 parked there without a job too). Nothing becomes READY or
    COMPLETED here. Every update re-checks what it read, so a pass is idempotent.
    Returns {"items": [failed item ids], "runs": [(run id, code)], "fanned_in": [run ids]}."""
    now = now or utcnow()
    in_fan_out = (_run.c.state == "RUNNING", _run.c.stage.in_(FANOUT_RUN_STAGES), _run.c.current_job_id.is_(None))
    failed: list[str] = []
    closed: list[tuple[str, str]] = []
    handed: list[str] = []
    with write_transaction(engine) as conn:
        rows = conn.execute(
            select(_items.c.id, _items.c.preview_job_id, _jobs.c.state)
            .join(_run, _run.c.id == _items.c.pipeline_run_id)
            .join(_jobs, _jobs.c.id == _items.c.preview_job_id)
            .where(*in_fan_out, _items.c.preview_state.in_(OPEN_ITEM_STATES), _jobs.c.state.in_(DEAD_ITEM_JOB_STATES))
            .order_by(_items.c.id)).all()
        for item_id, job_id, job_state in rows:
            changed = conn.execute(
                update(_items).where(
                    _items.c.id == item_id, _items.c.preview_job_id == job_id,
                    _items.c.preview_state.in_(OPEN_ITEM_STATES),
                    exists().where(and_(_jobs.c.id == job_id, _jobs.c.state == job_state)))
                .values(preview_state="FAILED", updated_at=now)).rowcount
            if changed == 1:
                failed.append(item_id)
        has_items = exists().where(_items.c.pipeline_run_id == _run.c.id)
        all_failed = ~exists().where(_items.c.pipeline_run_id == _run.c.id, _items.c.preview_state != "FAILED")
        finished = conn.execute(select(_run.c.id).where(*in_fan_out, has_items, all_failed)
                                .order_by(_run.c.id)).scalars().all()
        for run_id in finished:
            not_cancelled = conn.execute(
                select(_items.c.id).join(_jobs, _jobs.c.id == _items.c.preview_job_id)
                .where(_items.c.pipeline_run_id == run_id, _jobs.c.state != JobState.CANCELLED.value)).first()
            code = PREVIEWS_FAILED if not_cancelled is not None else DEAD_JOB_OUTCOMES[JobState.CANCELLED.value]
            changed = conn.execute(
                update(_run).where(_run.c.id == run_id, *in_fan_out, has_items, all_failed)
                .values(state="FAILED", outcome_code=code, finished_at=now, updated_at=now)).rowcount
            if changed == 1:
                closed.append((run_id, code))
        # S1.4-FANIN / S1.5-START: every item settled and at least one READY: the run goes to its successor's one job.
        none_open = ~exists().where(_items.c.pipeline_run_id == _run.c.id, _items.c.preview_state.in_(OPEN_ITEM_STATES))
        some_ready = exists().where(_items.c.pipeline_run_id == _run.c.id, _items.c.preview_state == "READY")
        handing = (_run.c.state == "RUNNING", _run.c.stage.in_((*FANOUT_RUN_STAGES, FAN_IN_RUN_STAGE)),
                   _run.c.current_job_id.is_(None), has_items, none_open, some_ready)
        settled = conn.execute(select(_run).where(*handing).order_by(_run.c.id)).mappings().all()
        for run in settled:
            successor, generation = FAN_IN_SUCCESSOR, run["retry_generation"]
            result = enqueue_in(conn, JobSpec(
                stage=successor.job_stage, resource_class=run_resource_class(successor, run["config_snapshot"]),
                payload={"run_id": run["id"], "account_id": run["account_id"], "generation": generation},
                idempotency_key=successor.key(run["id"], generation), pipeline_id=run["id"],
                account_id=run["account_id"],
                est_vram_mb=stage_est_vram_mb(successor, run["config_snapshot"])), now=now)
            if not result.created:                  # a contract violation: never hand back an old job (plan G1)
                log.warning("pipeline.fan_in.key_exists", run=run["id"], key=successor.key(run["id"], generation))
                continue
            changed = conn.execute(
                update(_run).where(_run.c.id == run["id"], *handing)
                .values(stage=successor.run_stage, current_job_id=result.job_id, updated_at=now)).rowcount
            if changed != 1:                        # unreachable under BEGIN IMMEDIATE; never leave the job behind
                raise RuntimeError(f"run {run['id']} moved during its fan-in")
            handed.append(run["id"])
    return {"items": failed, "runs": closed, "fanned_in": handed}


def restart_stage_in(conn: Connection, *, run: Mapping[str, Any], target: StageDef, from_stage: str, reason: str,
                     job_id: str | None, repin: dict[str, Any] | None = None, language: Any = asr_snapshot.UNSET,
                     new_state: str | None = None, max_redirects: int | None = None,
                     now: datetime | None = None) -> str:
    """Restart ``target`` for ``run`` under the next generation, inside the caller's write transaction.

    The caller has already established the right to do so (the lease fence for ``redirect``; a person command
    for retry_run later). One move: ``retry_generation`` + 1, the snapshot with its append-only history entry
    (and the re-pin / language override), the ``target`` job under the new generation's key, ``stage`` and
    ``current_job_id``. ``new_state="QUEUED"`` also reopens a FAILED run (outcome and finish time cleared).
    Returns the new job id. Raises StageConflict if the new key exists, RedirectLimitExceeded past the guard and
    ItemsExist once the run has ContentItems (S1.3-C-ITEMS: a new selection is a new PipelineRun).
    ``now`` must be timezone-aware (ValueError otherwise) and is used as UTC.
    """
    now = utcnow() if now is None else as_utc(now)
    if _has_items(conn, run["id"]):
        raise ItemsExist(f"run {run['id']} has ContentItems; they are created once per run")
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
