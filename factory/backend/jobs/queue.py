"""Job queue on SQLite with leases and fencing (spec §89–93, report section Q).

Rules this module enforces:

* Every write is a short BEGIN IMMEDIATE transaction; nothing here runs while
  slow work is in progress (spec §121). A worker leases, commits, works with
  no transaction open, then writes the result in a new transaction.
* Leasing is one atomic UPDATE ... WHERE id = (SELECT ...) RETURNING, so two
  workers can never lease the same job.
* Every write by a worker carries its lease token. If the lease was reclaimed
  or the job was cancelled, the write is rejected with LeaseLost (fencing).
* Every state change is checked against the transition table in states.py.
* One lease is one attempt. Deferring for a missing resource gives the
  attempt back.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, func, insert, select, update

from factory.backend.core.ids import hash_payload, new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job, PublicationAttempt, YouTubeTransfer
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs import social_journal
from factory.backend.jobs.retry import PermanentJobError, backoff_delay, classify
from factory.backend.jobs.states import (
    ACTIVE,
    LEASABLE,
    TERMINAL,
    ErrorClass,
    InvalidTransition,
    JobState,
    ResourceClass,
    check_transition,
)

S = JobState
_jobs = Job.__table__

MAX_ERROR_CHARS = 4000
YOUTUBE_UPLOAD_STAGE = "s3.youtube.upload"
X_UPLOAD_STAGE = "s3.x.publish"


class LeaseLost(Exception):
    """The lease was reclaimed, expired or the job was cancelled. Stop working on it."""


class JobNotFound(Exception):
    pass


@dataclass(frozen=True)
class JobSpec:
    stage: str
    resource_class: ResourceClass
    payload: dict[str, Any]
    priority: int = 0
    max_attempts: int = 4
    idempotency_key: str | None = None   # default: sha256(stage + payload)
    pipeline_id: str | None = None
    account_id: str | None = None
    est_vram_mb: int | None = None
    not_before: datetime | None = None

    def key(self) -> str:
        """Spec §91: the same stage on the same inputs is the same job."""
        return self.idempotency_key or hash_payload({"stage": self.stage, "payload": self.payload})


@dataclass(frozen=True)
class Lease:
    job_id: str
    token: str
    worker_uuid: str
    stage: str
    resource_class: str
    payload: dict[str, Any]
    attempt: int
    max_attempts: int
    expires_at: datetime
    est_vram_mb: int | None


@dataclass(frozen=True)
class EnqueueResult:
    job_id: str
    created: bool


class JobQueue:
    """The V1 LocalDbGateway: workers talk to the queue only through this class."""

    def __init__(
        self,
        engine: Engine,
        *,
        lease_ttl_s: float = 60.0,
        retry_base_s: float = 5.0,
        retry_cap_s: float = 600.0,
        rng: random.Random | None = None,
    ) -> None:
        self.engine = engine
        self.lease_ttl = timedelta(seconds=lease_ttl_s)
        self.retry_base_s = retry_base_s
        self.retry_cap_s = retry_cap_s
        self.rng = rng or random.Random()

    # -- producer side ---------------------------------------------------
    def enqueue(self, spec: JobSpec, *, now: datetime | None = None) -> EnqueueResult:
        with write_transaction(self.engine) as conn:
            return enqueue_in(conn, spec, now=now)

    # -- worker side -----------------------------------------------------
    def lease(self, worker_uuid: str, resource_class: ResourceClass | str, *, now: datetime | None = None,
              job_id: str | None = None, exclude_stage: str | tuple[str, ...] | None = None, x_account: str | None = None,
              allowed_stages: tuple[str, ...] | None = None) -> Lease | None:
        """Atomically take the best ready job of this class, or None.

        Returns None while the kill switch is engaged.
        """
        now = now or utcnow()
        token = new_ulid()
        expires = now + self.lease_ttl
        leasable = [s.value for s in LEASABLE]
        with write_transaction(self.engine) as conn:
            if kill_switch_engaged(conn):
                return None
            ready = select(_jobs.c.id).where(_jobs.c.resource_class == ResourceClass(resource_class).value,
                                              _jobs.c.state.in_(leasable), _jobs.c.next_attempt_at <= now)
            if job_id is not None:
                ready = ready.where(_jobs.c.id == job_id)
            if job_id is None or x_account is None:
                ready = ready.where(_jobs.c.stage != X_UPLOAD_STAGE)
            else:
                ready = ready.where(_jobs.c.stage == X_UPLOAD_STAGE, _jobs.c.account_id == x_account)
            if allowed_stages is not None:
                ready = ready.where(_jobs.c.stage.in_(allowed_stages))
            if exclude_stage is not None:
                ready = ready.where(_jobs.c.stage.not_in(exclude_stage) if isinstance(exclude_stage, tuple)
                                    else _jobs.c.stage != exclude_stage)
            pick = ready.order_by(_jobs.c.priority.desc(), _jobs.c.created_at, _jobs.c.id).limit(1).scalar_subquery()
            row = conn.execute(
                update(_jobs)
                .where(_jobs.c.id == pick, _jobs.c.state.in_(leasable))
                .values(
                    state=S.LEASED.value,
                    lease_owner=worker_uuid,
                    lease_token=token,
                    lease_acquired_at=now,
                    lease_expires_at=expires,
                    heartbeat_at=now,
                    attempts=_jobs.c.attempts + 1,
                    updated_at=now,
                )
                .returning(
                    _jobs.c.id, _jobs.c.stage, _jobs.c.resource_class, _jobs.c.payload,
                    _jobs.c.attempts, _jobs.c.max_attempts, _jobs.c.est_vram_mb,
                )
            ).first()
        if row is None:
            return None
        return Lease(
            job_id=row.id, token=token, worker_uuid=worker_uuid, stage=row.stage,
            resource_class=row.resource_class, payload=row.payload, attempt=row.attempts,
            max_attempts=row.max_attempts, expires_at=expires, est_vram_mb=row.est_vram_mb,
        )

    def start(self, lease: Lease, *, now: datetime | None = None) -> None:
        now = now or utcnow()
        with write_transaction(self.engine) as conn:
            self._fenced(conn, lease, S.RUNNING)
            conn.execute(
                update(_jobs).where(_jobs.c.id == lease.job_id)
                .values(state=S.RUNNING.value, started_at=now, updated_at=now)
            )

    def heartbeat(self, lease: Lease, *, now: datetime | None = None) -> datetime:
        """Extend the lease. Raises LeaseLost if it is no longer ours."""
        now = now or utcnow()
        expires = now + self.lease_ttl
        with write_transaction(self.engine) as conn:
            changed = conn.execute(
                update(_jobs)
                .where(
                    _jobs.c.id == lease.job_id,
                    _jobs.c.lease_token == lease.token,
                    _jobs.c.state.in_([s.value for s in ACTIVE]),
                )
                .values(heartbeat_at=now, lease_expires_at=expires, updated_at=now)
            ).rowcount
        if not changed:
            raise LeaseLost(f"job {lease.job_id}: lease {lease.token} is no longer valid")
        return expires

    def complete(self, lease: Lease, result: dict[str, Any] | None = None, *, now: datetime | None = None) -> JobState:
        now = now or utcnow()
        with write_transaction(self.engine) as conn:
            current = self._fenced(conn, lease, S.COMPLETED)
            if current["stage"] in (YOUTUBE_UPLOAD_STAGE, X_UPLOAD_STAGE, social_journal.STAGE):
                recorded = _finish_claimed_upload(conn, lease.job_id, current["stage"], current["state"], now)
                if recorded is None:
                    raise PermanentJobError("Cannot complete an upload without a recorded submission attempt.")
                return recorded
            conn.execute(
                update(_jobs).where(_jobs.c.id == lease.job_id)
                .values(state=S.COMPLETED.value, result=result, finished_at=now, error_class=None,
                        last_error=None, **_cleared_lease(now))
            )
        return S.COMPLETED

    def fail(
        self,
        lease: Lease,
        error: BaseException | str,
        *,
        error_class: ErrorClass | None = None,
        now: datetime | None = None,
    ) -> JobState:
        """Record a failed attempt; returns the new state.

        TRANSIENT with attempts left -> RETRY_SCHEDULED (backoff + jitter);
        TRANSIENT exhausted -> DEAD_LETTER; PERMANENT -> FAILED (spec §92–93).
        """
        now = now or utcnow()
        if error_class is None:
            error_class = classify(error) if isinstance(error, BaseException) else ErrorClass.PERMANENT
        message = _describe(error)
        with write_transaction(self.engine) as conn:
            current = self._fenced(conn, lease, None)
            recorded = _finish_claimed_upload(conn, lease.job_id, current["stage"], current["state"], now)
            if recorded is not None:
                return recorded
            target, next_at = self._after_failure(error_class, current["attempts"], current["max_attempts"], now)
            check_transition(current["state"], target)
            if current["stage"] == social_journal.STAGE and target in (S.FAILED, S.DEAD_LETTER):
                social_journal.append(conn, lease.job_id, "BLOCKED")
            conn.execute(
                update(_jobs).where(_jobs.c.id == lease.job_id)
                .values(state=target.value, error_class=error_class.value, last_error=message,
                        next_attempt_at=next_at, finished_at=None if target is S.RETRY_SCHEDULED else now,
                        **_cleared_lease(now))
            )
        return target

    def defer(
        self,
        lease: Lease,
        delay_s: float,
        *,
        reason: str,
        state: JobState = S.WAITING_RESOURCE,
        now: datetime | None = None,
    ) -> JobState:
        """Hand the job back without counting an attempt (e.g. GPU busy, not enough VRAM)."""
        now = now or utcnow()
        with write_transaction(self.engine) as conn:
            current = self._fenced(conn, lease, state)
            recorded = _finish_claimed_upload(conn, lease.job_id, current["stage"], current["state"], now)
            if recorded is not None:
                return recorded
            conn.execute(
                update(_jobs).where(_jobs.c.id == lease.job_id)
                .values(state=state.value, attempts=_jobs.c.attempts - 1, last_error=reason,
                        next_attempt_at=now + timedelta(seconds=delay_s), **_cleared_lease(now))
            )
        return state

    # -- control side ----------------------------------------------------
    def cancel(self, job_id: str, *, reason: str = "cancelled", now: datetime | None = None) -> bool:
        """Cancel a job. A worker holding its lease sees LeaseLost on its next heartbeat.

        Returns True only if the job entered CANCELLED. A claimed upload retains its recorded outcome.
        """
        with write_transaction(self.engine) as conn:
            return cancel_in(conn, job_id, reason=reason, now=now)

    def requeue(self, job_id: str, *, reset_attempts: bool = True, now: datetime | None = None) -> None:
        """UI action RETRY / RESUME for DEAD_LETTER, FAILED and WAITING_* jobs (spec §93)."""
        with write_transaction(self.engine) as conn:
            requeue_in(conn, job_id, reset_attempts=reset_attempts, now=now)

    def reclaim_expired(self, *, now: datetime | None = None,
                        stage_prefixes: Mapping[str, str] | None = None) -> list[str]:
        """Take back leases whose heartbeat stopped (worker died or hung).

        ``stage_prefixes`` maps a stage to a prefix of the recorded reason (a machine-readable outcome marker)."""
        now = now or utcnow()
        return self._reclaim(
            [_jobs.c.lease_expires_at < now],
            reason="lease expired: worker stopped sending heartbeats",
            now=now, stage_prefixes=stage_prefixes,
        )

    def reclaim_expired_x(self, job_id: str) -> None:
        now = utcnow()
        self._reclaim([_jobs.c.id == job_id, _jobs.c.stage == X_UPLOAD_STAGE,
                       _jobs.c.lease_expires_at <= now], reason="X operator lease expired", now=now,
                      count_attempt=False)

    def reclaim_owned_by(self, worker_uuid: str, *, reason: str, now: datetime | None = None,
                         stage_prefixes: Mapping[str, str] | None = None) -> list[str]:
        """Take back every lease of a worker known to be dead, without waiting for expiry."""
        return self._reclaim([_jobs.c.lease_owner == worker_uuid], reason=reason, now=now or utcnow(),
                             stage_prefixes=stage_prefixes)

    def release_owned_by(self, worker_uuid: str, *, reason: str, now: datetime | None = None) -> list[str]:
        """Hand back the leases of a worker the factory stopped on purpose (shutdown, kill switch).

        Not the job's fault, so the attempt is given back and it runs again at once.
        """
        return self._reclaim([_jobs.c.lease_owner == worker_uuid], reason=reason, now=now or utcnow(),
                             count_attempt=False)

    # -- reads -------------------------------------------------------------
    def get(self, job_id: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(select(_jobs).where(_jobs.c.id == job_id)).mappings().first()
        if row is None:
            raise JobNotFound(job_id)
        return dict(row)

    def counts(self) -> dict[str, dict[str, int]]:
        """{resource_class: {state: n}} for dashboards and doctor."""
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(_jobs.c.resource_class, _jobs.c.state, func.count())
                .group_by(_jobs.c.resource_class, _jobs.c.state)
            ).all()
        out: dict[str, dict[str, int]] = {}
        for resource_class, state, n in rows:
            out.setdefault(resource_class, {})[state] = n
        return out

    # -- internals ---------------------------------------------------------
    def _fenced(self, conn: Connection, lease: Lease, target: JobState | None) -> dict[str, Any]:
        """Load the job only if ``lease`` still owns it; check the transition to ``target``."""
        row = conn.execute(
            select(_jobs.c.stage, _jobs.c.state, _jobs.c.attempts, _jobs.c.max_attempts)
            .where(_jobs.c.id == lease.job_id, _jobs.c.lease_token == lease.token)
        ).mappings().first()
        if row is None or JobState(row["state"]) not in ACTIVE:
            raise LeaseLost(f"job {lease.job_id}: lease {lease.token} is no longer valid")
        if target is not None:
            check_transition(row["state"], target)
        return dict(row)

    def _after_failure(
        self, error_class: ErrorClass, attempts: int, max_attempts: int, now: datetime
    ) -> tuple[JobState, datetime]:
        if error_class is ErrorClass.PERMANENT:
            return S.FAILED, now
        if attempts >= max_attempts:
            return S.DEAD_LETTER, now
        delay = backoff_delay(attempts, base_s=self.retry_base_s, cap_s=self.retry_cap_s, rng=self.rng)
        return S.RETRY_SCHEDULED, now + delay

    def _reclaim(self, conditions: list[Any], *, reason: str, now: datetime, count_attempt: bool = True,
                 stage_prefixes: Mapping[str, str] | None = None) -> list[str]:
        reclaimed: list[str] = []
        with write_transaction(self.engine) as conn:
            rows = conn.execute(
                select(_jobs.c.id, _jobs.c.state, _jobs.c.attempts, _jobs.c.max_attempts, _jobs.c.stage)
                .where(_jobs.c.state.in_([s.value for s in ACTIVE]), *conditions)
            ).all()
            for row in rows:
                if _finish_claimed_upload(conn, row.id, row.stage, row.state, now) is not None:
                    reclaimed.append(row.id)
                    continue
                if count_attempt:
                    target, next_at = self._after_failure(ErrorClass.TRANSIENT, row.attempts, row.max_attempts, now)
                    attempts = row.attempts
                else:
                    target, next_at, attempts = S.RETRY_SCHEDULED, now, max(0, row.attempts - 1)
                check_transition(row.state, target)
                conn.execute(
                    update(_jobs).where(_jobs.c.id == row.id)
                    .values(state=target.value, attempts=attempts, error_class=ErrorClass.TRANSIENT.value,
                            last_error=_describe((stage_prefixes or {}).get(row.stage, "") + reason),
                            next_attempt_at=next_at,
                            finished_at=None if target is S.RETRY_SCHEDULED else now, **_cleared_lease(now))
                )
                reclaimed.append(row.id)
        return reclaimed


def _finish_claimed_upload(conn: Connection, job_id: str, stage: str, state: str, now: datetime) -> JobState | None:
    """Once a submission may have crossed the network, only its durable receipt can confirm success."""
    if stage == social_journal.STAGE:
        return social_journal.settle(conn, job_id, state, now)
    if stage == X_UPLOAD_STAGE and state == S.RUNNING:
        progress = conn.execute(select(_jobs.c.result).where(_jobs.c.id == job_id)).scalar()
        if progress and progress.get("inflight"):
            check_transition(state, S.PUBLISH_STATUS_UNKNOWN)
            conn.execute(update(_jobs).where(_jobs.c.id == job_id).values(
                state=S.PUBLISH_STATUS_UNKNOWN.value, last_error="X acknowledgement unknown; do not resend.",
                **_cleared_lease(now)))
            return S.PUBLISH_STATUS_UNKNOWN
    if stage != YOUTUBE_UPLOAD_STAGE or state != S.RUNNING:
        return None
    row = conn.execute(select(PublicationAttempt.state, PublicationAttempt.publication_id, PublicationAttempt.video_id)
                       .where(PublicationAttempt.job_id == job_id)).one_or_none()
    if row is None:
        return None  # The submission boundary was never committed. Ordinary recovery applies.
    if row.state == "UPLOAD_ACCEPTED":
        target = S.COMPLETED
        values = dict(result={"publication_id": row.publication_id, "video_id": row.video_id, "state": row.state},
                      finished_at=now, last_error=None)
    else:
        target = S.PUBLISH_STATUS_UNKNOWN
        if row.state == "SUBMITTING":
            conn.execute(update(PublicationAttempt).where(PublicationAttempt.job_id == job_id)
                         .values(state="PUBLISH_STATUS_UNKNOWN"))
        values = dict(finished_at=None, last_error="Upload outcome unknown. Reconcile the original attempt.")
    check_transition(S.RUNNING, target)
    conn.execute(update(_jobs).where(_jobs.c.id == job_id, _jobs.c.state == S.RUNNING)
                 .values(state=target.value, error_class=None, **values, **_cleared_lease(now)))
    return target


def complete_accepted_upload_in(conn: Connection, job_id: str, publication_id: str, video_id: str) -> None:
    """An actual late response may complete the original job after local recovery parked it."""
    check_transition(S.PUBLISH_STATUS_UNKNOWN, S.COMPLETED)
    now = utcnow()
    recorded = select(PublicationAttempt.job_id).where(
        PublicationAttempt.job_id == job_id, PublicationAttempt.publication_id == publication_id,
        PublicationAttempt.state == "UPLOAD_ACCEPTED", PublicationAttempt.video_id == video_id).exists()
    conn.execute(update(_jobs).where(_jobs.c.id == job_id, _jobs.c.stage == YOUTUBE_UPLOAD_STAGE,
                                    _jobs.c.state == S.PUBLISH_STATUS_UNKNOWN, recorded)
                 .values(state=S.COMPLETED.value, result={"publication_id": publication_id, "video_id": video_id,
                                                         "state": "UPLOAD_ACCEPTED"},
                         finished_at=now, updated_at=now, error_class=None, last_error=None))


def enqueue_in(conn: Connection, spec: JobSpec, *, now: datetime | None = None) -> EnqueueResult:
    """Enqueue on the caller's open write transaction, so a command and its job commit together."""
    now = now or utcnow()
    key = spec.key()
    existing = conn.execute(select(_jobs.c.id).where(_jobs.c.idempotency_key == key)).scalar_one_or_none()
    if existing is not None:
        return EnqueueResult(existing, created=False)
    job_id = new_ulid()
    conn.execute(
        insert(_jobs).values(
            id=job_id,
            pipeline_id=spec.pipeline_id,
            account_id=spec.account_id,
            stage=spec.stage,
            resource_class=ResourceClass(spec.resource_class).value,
            state=S.QUEUED.value,
            priority=spec.priority,
            idempotency_key=key,
            payload=spec.payload,
            est_vram_mb=spec.est_vram_mb,
            attempts=0,
            max_attempts=spec.max_attempts,
            next_attempt_at=spec.not_before or now,
            created_at=now,
            updated_at=now,
        )
    )
    return EnqueueResult(job_id, created=True)


def cancel_in(conn: Connection, job_id: str, *, reason: str = "cancelled", now: datetime | None = None,
              x_account: str | None = None, social_account: str | None = None) -> bool:
    """Cancel in the caller's transaction. Return True only when cancellation was recorded."""
    now = now or utcnow()
    row = conn.execute(select(_jobs.c.stage, _jobs.c.state, _jobs.c.account_id).where(_jobs.c.id == job_id)).one_or_none()
    if row is None:
        raise JobNotFound(job_id)
    if row.stage == social_journal.STAGE:
        if not social_account or row.account_id != social_account:
            raise InvalidTransition(row.state, S.CANCELLED)
        if row.state == S.PUBLISH_STATUS_UNKNOWN:
            return False
    if row.stage == X_UPLOAD_STAGE:
        if x_account is None or row.account_id != x_account:
            raise InvalidTransition(row.state, S.CANCELLED)
        if row.state == S.PUBLISH_STATUS_UNKNOWN:
            return False
    if row.stage == YOUTUBE_UPLOAD_STAGE and row.state in (S.RUNNING, S.PUBLISH_STATUS_UNKNOWN):
        stopped = conn.execute(update(YouTubeTransfer).where(YouTubeTransfer.job_id == job_id)
                               .values(stopped=True)).rowcount
        if stopped and row.state == S.PUBLISH_STATUS_UNKNOWN:
            return False  # Remote outcome remains uncertain. No further media may be sent.
    if row.state in TERMINAL or _finish_claimed_upload(conn, job_id, row.stage, row.state, now) is not None:
        return False
    check_transition(row.state, S.CANCELLED)
    if row.stage == social_journal.STAGE:
        social_journal.append(conn, job_id, "CANCELLED")
    conn.execute(
        update(_jobs).where(_jobs.c.id == job_id)
        .values(state=S.CANCELLED.value, last_error=reason, finished_at=now, **_cleared_lease(now))
    )
    return True


def resume_muse_read_in(conn: Connection, job_id: str, operation: str) -> None:
    """Only Studio can authorize a read on its verified timeout, inside the same write transaction."""
    row = conn.execute(select(_jobs.c.state, _jobs.c.stage, _jobs.c.result).where(_jobs.c.id == job_id)).one()
    if row.stage != "creative.studio.muse_mock" or row.state != S.FAILED or (row.result or {}).get("phase") != "POLLING":
        raise InvalidTransition(row.state, S.QUEUED)
    check_transition(row.state, S.QUEUED)
    now = utcnow()
    conn.execute(update(_jobs).where(_jobs.c.id == job_id).values(
        state=S.QUEUED.value, next_attempt_at=now, finished_at=None, updated_at=now,
        last_error=None, error_class=None, result=dict(row.result, phase="RECHECK_QUEUED", recheck_id=operation)))


def requeue_in(conn: Connection, job_id: str, *, reset_attempts: bool = True, now: datetime | None = None) -> None:
    """``JobQueue.requeue`` on the caller's open write transaction (DECISIONS S2.2-QUEUE)."""
    now = now or utcnow()
    state = _state_in(conn, job_id)
    if conn.execute(select(_jobs.c.stage).where(_jobs.c.id == job_id)).scalar() in (
            X_UPLOAD_STAGE, social_journal.STAGE, "creative.studio.muse_mock", "creative.studio.muse"):
        raise InvalidTransition(state, S.QUEUED)
    if state is S.PUBLISH_STATUS_UNKNOWN:
        # Section 102 reserves this transition for reconciliation after the remote outcome is known.
        raise InvalidTransition(state, S.QUEUED)
    check_transition(state, S.QUEUED)
    values: dict[str, Any] = {"state": S.QUEUED.value, "next_attempt_at": now, "finished_at": None, "updated_at": now}
    if reset_attempts:
        values["attempts"] = 0
    conn.execute(update(_jobs).where(_jobs.c.id == job_id).values(**values))


def _state_in(conn: Connection, job_id: str) -> JobState:
    state = conn.execute(select(_jobs.c.state).where(_jobs.c.id == job_id)).scalar_one_or_none()
    if state is None:
        raise JobNotFound(job_id)
    return JobState(state)


def _cleared_lease(now: datetime) -> dict[str, Any]:
    return {"lease_owner": None, "lease_token": None, "lease_expires_at": None, "updated_at": now}


def _describe(error: BaseException | str) -> str:
    text = error if isinstance(error, str) else f"{type(error).__name__}: {error}"
    return text[:MAX_ERROR_CHARS]
