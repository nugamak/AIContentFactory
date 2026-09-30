from __future__ import annotations

import multiprocessing
import random
import sqlite3
from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

from factory.backend.core.ids import utcnow
from factory.backend.database.base import make_engine
from factory.backend.jobs.control import get_kill_switch, set_kill_switch
from factory.backend.jobs.queue import JobQueue, JobSpec, LeaseLost
from factory.backend.jobs.retry import PermanentJobError, TransientJobError, backoff_delay, classify
from factory.backend.jobs.states import ALLOWED, ErrorClass, InvalidTransition, JobState, ResourceClass, check_transition

CPU = ResourceClass.CPU


@pytest.fixture
def engine(migrated):
    engine = make_engine(migrated.db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def queue(engine):
    return JobQueue(engine, lease_ttl_s=60, rng=random.Random(7))


def spec(n: int = 0, **kw) -> JobSpec:
    return JobSpec(stage="diag.noop", resource_class=kw.pop("resource_class", CPU), payload={"n": n}, **kw)


# -- state machine and retry ------------------------------------------------

def test_every_state_has_a_transition_row():
    assert set(ALLOWED) == set(JobState)


def test_invalid_transition_raises():
    check_transition(JobState.QUEUED, JobState.LEASED)
    with pytest.raises(InvalidTransition):
        check_transition(JobState.COMPLETED, JobState.QUEUED)
    with pytest.raises(InvalidTransition):
        check_transition(JobState.QUEUED, JobState.COMPLETED)


def test_publish_status_unknown_is_never_auto_retried():
    assert JobState.RETRY_SCHEDULED not in ALLOWED[JobState.PUBLISH_STATUS_UNKNOWN]


def test_error_classification():
    assert classify(TimeoutError()) is ErrorClass.TRANSIENT
    assert classify(ConnectionResetError()) is ErrorClass.TRANSIENT
    assert classify(TransientJobError("503")) is ErrorClass.TRANSIENT
    assert classify(PermanentJobError("broken file")) is ErrorClass.PERMANENT
    assert classify(ValueError("unknown")) is ErrorClass.PERMANENT
    busy = OperationalError("UPDATE jobs", {}, sqlite3.OperationalError("database is locked"))
    assert classify(busy) is ErrorClass.TRANSIENT


def test_backoff_is_full_jitter_and_capped():
    rng = random.Random(1)
    for attempt in range(1, 12):
        delay = backoff_delay(attempt, base_s=5, cap_s=600, rng=rng).total_seconds()
        assert 0 <= delay <= min(600, 5 * 2 ** (attempt - 1))


# -- queue ------------------------------------------------------------------

def test_enqueue_is_idempotent(queue):
    first = queue.enqueue(spec(1))
    second = queue.enqueue(spec(1))
    assert first.created and not second.created
    assert first.job_id == second.job_id
    assert queue.enqueue(spec(2)).job_id != first.job_id


def test_lease_run_complete(queue):
    job_id = queue.enqueue(spec()).job_id
    lease = queue.lease("w1", CPU)
    assert lease is not None and lease.job_id == job_id and lease.attempt == 1
    assert queue.lease("w2", CPU) is None            # nothing else is ready
    queue.start(lease)
    queue.heartbeat(lease)
    queue.complete(lease, {"ok": True})
    row = queue.get(job_id)
    assert row["state"] == "COMPLETED" and row["result"] == {"ok": True}
    assert row["lease_token"] is None


def test_lease_respects_resource_class_priority_and_not_before(queue):
    now = utcnow()
    queue.enqueue(spec(1, resource_class=ResourceClass.GPU), now=now)
    low = queue.enqueue(spec(2, priority=0), now=now).job_id
    high = queue.enqueue(spec(3, priority=5), now=now).job_id
    queue.enqueue(spec(4, priority=9, not_before=now + timedelta(hours=1)), now=now)
    assert queue.lease("w", CPU, now=now).job_id == high
    assert queue.lease("w", CPU, now=now).job_id == low
    assert queue.lease("w", CPU, now=now) is None


def test_kill_switch_blocks_new_leases(queue, engine):
    queue.enqueue(spec())
    set_kill_switch(engine, True, actor="test", reason="stop all")
    assert get_kill_switch(engine)["engaged"] is True
    assert queue.lease("w", CPU) is None
    set_kill_switch(engine, False, actor="test")
    assert queue.lease("w", CPU) is not None


def test_transient_failure_retries_then_dead_letters(queue):
    now = utcnow()
    job_id = queue.enqueue(spec(max_attempts=2), now=now).job_id
    lease = queue.lease("w", CPU, now=now)
    queue.start(lease, now=now)
    assert queue.fail(lease, TimeoutError("slow API"), now=now) is JobState.RETRY_SCHEDULED
    row = queue.get(job_id)
    assert row["error_class"] == "TRANSIENT"
    assert now <= row["next_attempt_at"] <= now + timedelta(seconds=5)

    later = now + timedelta(minutes=10)
    lease = queue.lease("w", CPU, now=later)
    assert lease.attempt == 2
    queue.start(lease, now=later)
    assert queue.fail(lease, TimeoutError("slow API"), now=later) is JobState.DEAD_LETTER

    queue.requeue(job_id)                             # UI action RETRY
    assert queue.get(job_id)["state"] == "QUEUED" and queue.get(job_id)["attempts"] == 0


def test_permanent_failure_is_not_retried(queue):
    job_id = queue.enqueue(spec()).job_id
    lease = queue.lease("w", CPU)
    queue.start(lease)
    assert queue.fail(lease, PermanentJobError("corrupt file")) is JobState.FAILED
    assert queue.lease("w", CPU) is None
    assert queue.get(job_id)["last_error"] == "PermanentJobError: corrupt file"


def test_defer_gives_the_attempt_back(queue):
    now = utcnow()
    job_id = queue.enqueue(spec(resource_class=ResourceClass.GPU), now=now).job_id
    lease = queue.lease("w", ResourceClass.GPU, now=now)
    queue.defer(lease, 30, reason="GPU busy", now=now)
    row = queue.get(job_id)
    assert row["state"] == "WAITING_RESOURCE" and row["attempts"] == 0
    assert queue.lease("w", ResourceClass.GPU, now=now) is None
    assert queue.lease("w", ResourceClass.GPU, now=now + timedelta(seconds=31)).attempt == 1


def test_expired_lease_is_reclaimed_and_old_owner_is_fenced(queue):
    now = utcnow()
    job_id = queue.enqueue(spec(), now=now).job_id
    stale = queue.lease("w-dead", CPU, now=now)
    queue.start(stale, now=now)

    assert queue.reclaim_expired(now=now + timedelta(seconds=30)) == []      # still valid
    assert queue.reclaim_expired(now=now + timedelta(seconds=61)) == [job_id]
    assert queue.get(job_id)["state"] == "RETRY_SCHEDULED"

    fresh = queue.lease("w-new", CPU, now=now + timedelta(minutes=15))
    assert fresh.job_id == job_id and fresh.token != stale.token
    for write in (lambda: queue.heartbeat(stale), lambda: queue.complete(stale, {}),
                  lambda: queue.fail(stale, "late")):
        with pytest.raises(LeaseLost):
            write()
    queue.start(fresh)
    queue.complete(fresh, {"by": "w-new"})
    assert queue.get(job_id)["result"] == {"by": "w-new"}


def test_cancel_fences_the_running_worker(queue):
    job_id = queue.enqueue(spec()).job_id
    lease = queue.lease("w", CPU)
    queue.start(lease)
    assert queue.cancel(job_id) is True
    with pytest.raises(LeaseLost):
        queue.heartbeat(lease)
    assert queue.cancel(job_id) is False              # already terminal


def test_reclaim_owned_by_dead_worker(queue):
    a = queue.enqueue(spec(1)).job_id
    queue.enqueue(spec(2))
    lease = queue.lease("w-dead", CPU)
    queue.lease("w-alive", CPU)
    assert queue.reclaim_owned_by("w-dead", reason="worker process is gone") == [lease.job_id] == [a]


# -- concurrency: 4 processes race for the same jobs (report section AK) -----

def _race_worker(db_url: str, worker: str, out: multiprocessing.Queue) -> None:
    engine = make_engine(db_url)
    queue = JobQueue(engine)
    got = []
    while (lease := queue.lease(worker, ResourceClass.CPU)) is not None:
        queue.start(lease)
        queue.complete(lease, {"worker": worker})
        got.append(lease.job_id)
    engine.dispose()
    out.put(got)


def test_four_processes_never_lease_the_same_job(queue, migrated):
    ids = {queue.enqueue(spec(n)).job_id for n in range(60)}
    ctx = multiprocessing.get_context("spawn")
    out = ctx.Queue()
    procs = [ctx.Process(target=_race_worker, args=(migrated.db_url, f"w{i}", out)) for i in range(4)]
    for p in procs:
        p.start()
    results = [out.get(timeout=120) for _ in procs]
    for p in procs:
        p.join(timeout=30)
        assert p.exitcode == 0
    leased = [job for chunk in results for job in chunk]
    assert len(leased) == len(set(leased)) == 60
    assert set(leased) == ids
    assert queue.counts() == {"CPU": {"COMPLETED": 60}}
