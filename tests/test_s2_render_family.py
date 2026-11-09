"""S2.2A: the approval-render job family on the real queue (DECISIONS S2.2-FAMILY, S2.2-STATES, S2.2-QUEUE).

Contiguous generations, deduplication of every live state, requeue of the same row, the next generation above CANCELLED
or COMPLETED, the invariant failures, the transaction-aware queue moves, the generic queue controls and concurrent
requests: each case drives real ``jobs`` rows through the real queue functions."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import make_engine, write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import EnqueueResult, JobQueue, JobSpec, cancel_in, requeue_in
from factory.backend.jobs.states import InvalidTransition, JobState, ResourceClass
from factory.backend.review import family

STAGE = "s2.approval_render"
PK = "a" * 64
_jobs = Job.__table__


@pytest.fixture
def engine(migrated):
    engine = make_engine(migrated.db_url)
    yield engine
    engine.dispose()


def spec_for(producer_key: str = PK):
    def build(idempotency_key: str) -> JobSpec:
        return JobSpec(stage=STAGE, resource_class=ResourceClass.CPU, payload={"producer_key": producer_key},
                       priority=10, idempotency_key=idempotency_key)
    return build


def ensure(engine, producer_key: str = PK) -> family.Ensured:
    with write_transaction(engine) as conn:
        return family.ensure(conn, stage=STAGE, producer_key=producer_key, spec_for=spec_for(producer_key))


def generations(engine, producer_key: str = PK) -> list[dict]:
    with engine.connect() as conn:
        return family.generations(conn, stage=STAGE, producer_key=producer_key)


def all_rows(engine) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(_jobs).order_by(_jobs.c.created_at, _jobs.c.id)).mappings()]


def set_state(engine, job_id: str, state: str, **values) -> None:
    with write_transaction(engine) as conn:
        conn.execute(update(_jobs).where(_jobs.c.id == job_id).values(state=state, **values))


# -- the key ------------------------------------------------------------------------------------------------------------

def test_the_family_key_is_deterministic_bounded_and_strict():
    assert family.key(PK, 0) == "s2ar:" + "a" * 52 + ":g0"
    assert family.key("0123456789abcdef" * 4, 7) == "s2ar:0123456789abcdef0123456789abcdef0123456789abcdef0123:g7"
    assert len(family.key(PK, 99_999)) == 64
    with pytest.raises(ValueError):
        family.key(PK, 100_000)                                                  # longer than jobs.idempotency_key
    for bad in ("A" * 64, "a" * 63, "g" * 64, ""):
        with pytest.raises(ValueError):
            family.key(bad, 0)
    for bad_generation in (-1, True, 1.0):
        with pytest.raises(ValueError):
            family.key(PK, bad_generation)


# -- the table of S2.2-FAMILY ---------------------------------------------------------------------------------------------

def test_the_first_request_creates_generation_zero(engine):
    ensured = ensure(engine)
    assert (ensured.generation, ensured.action) == (0, "CREATED")
    (row,) = all_rows(engine)
    assert (row["id"], row["idempotency_key"], row["stage"], row["state"], row["priority"]) == (
        ensured.job_id, family.key(PK, 0), STAGE, "QUEUED", 10)


@pytest.mark.parametrize("state", sorted(s.value for s in family.LIVE))
def test_every_live_state_is_deduplicated(engine, state):
    first = ensure(engine)
    set_state(engine, first.job_id, state)
    again = ensure(engine)
    assert (again.job_id, again.generation, again.action) == (first.job_id, 0, "EXISTING")
    assert [r["state"] for r in all_rows(engine)] == [state]                     # nothing written


@pytest.mark.parametrize("state", ["FAILED", "DEAD_LETTER"])
def test_a_failed_or_dead_lettered_job_is_requeued_in_place(engine, state):
    first = ensure(engine)
    set_state(engine, first.job_id, state, attempts=4, last_error="RENDER_FAILED: x", finished_at=utcnow())
    again = ensure(engine)
    assert (again.job_id, again.generation, again.action) == (first.job_id, 0, "REQUEUED")
    (row,) = all_rows(engine)
    assert (row["state"], row["attempts"], row["finished_at"]) == ("QUEUED", 0, None)


@pytest.mark.parametrize("state", ["CANCELLED", "COMPLETED"])
def test_a_cancelled_or_completed_job_opens_the_next_contiguous_generation(engine, state):
    first = ensure(engine)
    set_state(engine, first.job_id, state)
    again = ensure(engine)
    assert (again.generation, again.action) == (1, "CREATED") and again.job_id != first.job_id
    assert [r["idempotency_key"] for r in generations(engine)] == [family.key(PK, 0), family.key(PK, 1)]
    assert ensure(engine).job_id == again.job_id                                 # the new generation is the live one


def test_a_long_history_stays_contiguous_and_only_the_last_generation_moves(engine):
    g0 = ensure(engine)
    JobQueue(engine).cancel(g0.job_id)
    g1 = ensure(engine)
    set_state(engine, g1.job_id, "FAILED")
    assert ensure(engine) == family.Ensured(g1.job_id, 1, "REQUEUED")
    set_state(engine, g1.job_id, "COMPLETED")
    g2 = ensure(engine)
    JobQueue(engine).cancel(g2.job_id)
    g3 = ensure(engine)
    history = generations(engine)
    assert [r["idempotency_key"] for r in history] == [family.key(PK, n) for n in range(4)]
    assert [r["id"] for r in history] == [g0.job_id, g1.job_id, g2.job_id, g3.job_id]
    assert [r["state"] for r in history] == ["CANCELLED", "COMPLETED", "CANCELLED", "QUEUED"]


def test_another_identity_has_its_own_family(engine):
    mine, theirs = ensure(engine), ensure(engine, "b" * 64)
    assert mine.job_id != theirs.job_id and (mine.generation, theirs.generation) == (0, 0)


# -- invariant failures (S2.2-STATES) -----------------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["WAITING_APPROVAL", "WAITING_QUOTA", "PUBLISH_STATUS_UNKNOWN"])
def test_a_state_the_render_never_uses_is_an_invariant_failure_not_a_live_job(engine, state):
    first = ensure(engine)
    set_state(engine, first.job_id, state)
    with pytest.raises(family.FamilyInvariant, match="never uses"):
        ensure(engine)
    assert len(all_rows(engine)) == 1


def test_an_earlier_generation_that_can_still_move_is_an_invariant_failure(engine):
    g0 = ensure(engine)
    set_state(engine, g0.job_id, "CANCELLED")
    ensure(engine)
    set_state(engine, g0.job_id, "FAILED")                                         # impossible through the queue
    with pytest.raises(family.FamilyInvariant, match="earlier generation"):
        ensure(engine)


@pytest.mark.parametrize("change", [{"stage": "s1.preview"}, {"payload": {"producer_key": "c" * 64}}])
def test_a_row_that_is_not_the_familys_under_its_key_is_an_invariant_failure(engine, change):
    now = utcnow()
    with write_transaction(engine) as conn:
        conn.execute(insert(_jobs).values(**{
            "id": new_ulid(), "stage": STAGE, "resource_class": "CPU", "state": "QUEUED", "priority": 0,
            "idempotency_key": family.key(PK, 0), "payload": {"producer_key": PK}, "attempts": 0, "max_attempts": 4,
            "next_attempt_at": now, "created_at": now, "updated_at": now, **change}))
    with pytest.raises(family.FamilyInvariant, match="not this family"):
        ensure(engine)


def test_an_enqueue_that_does_not_create_the_new_generation_is_an_invariant_failure(engine, monkeypatch):
    existing = ensure(engine)
    set_state(engine, existing.job_id, "CANCELLED")
    monkeypatch.setattr(family, "enqueue_in", lambda conn, spec: EnqueueResult(existing.job_id, created=False))
    with pytest.raises(family.FamilyInvariant, match="already exists"):
        ensure(engine)


def test_a_spec_must_carry_the_family_key(engine):
    with pytest.raises(ValueError, match="family key"), write_transaction(engine) as conn:
        family.ensure(conn, stage=STAGE, producer_key=PK,
                      spec_for=lambda _key: JobSpec(stage=STAGE, resource_class=ResourceClass.CPU,
                                                    payload={"producer_key": PK}, idempotency_key="other-key"))
    assert all_rows(engine) == []


# -- the generic queue controls and the transaction-aware moves (S2.2-QUEUE) -------------------------------------------

def test_the_generic_queue_controls_never_create_a_second_live_job(engine):
    queue = JobQueue(engine)
    g0 = ensure(engine)
    assert queue.cancel(g0.job_id) is True                                          # Control Center: cancel
    g1 = ensure(engine)
    with pytest.raises(InvalidTransition):
        queue.requeue(g0.job_id)                                                    # an older generation never moves
    set_state(engine, g1.job_id, "FAILED")
    queue.requeue(g1.job_id)                                                        # Control Center: retry
    assert ensure(engine) == family.Ensured(g1.job_id, 1, "EXISTING")
    set_state(engine, g1.job_id, "DEAD_LETTER")
    assert queue.cancel(g1.job_id) is True                                          # DISCARD of a dead letter
    g2 = ensure(engine)
    live = [r for r in generations(engine) if JobState(r["state"]) in family.LIVE]
    assert [r["id"] for r in live] == [g2.job_id] and g2.generation == 2


def test_requeue_in_and_cancel_in_move_on_the_callers_transaction(engine):
    job = ensure(engine)
    set_state(engine, job.job_id, "FAILED", attempts=3)

    class Rollback(Exception):
        pass

    with pytest.raises(Rollback), write_transaction(engine) as conn:
        requeue_in(conn, job.job_id)
        assert conn.execute(select(_jobs.c.state).where(_jobs.c.id == job.job_id)).scalar() == "QUEUED"
        raise Rollback                                                              # the caller's transaction decides
    assert [(r["state"], r["attempts"]) for r in all_rows(engine)] == [("FAILED", 3)]
    with write_transaction(engine) as conn:
        requeue_in(conn, job.job_id, reset_attempts=False)
    assert [(r["state"], r["attempts"]) for r in all_rows(engine)] == [("QUEUED", 3)]
    with write_transaction(engine) as conn:
        assert cancel_in(conn, job.job_id, reason="superseded") is True
    (row,) = all_rows(engine)
    assert (row["state"], row["last_error"], row["lease_token"]) == ("CANCELLED", "superseded", None)
    with write_transaction(engine) as conn:
        assert cancel_in(conn, job.job_id) is False                                 # already finished
    for state in ("COMPLETED", "FAILED"):
        set_state(engine, job.job_id, state)
        with write_transaction(engine) as conn:
            assert cancel_in(conn, job.job_id) is False
    set_state(engine, job.job_id, "PUBLISH_STATUS_UNKNOWN")
    with pytest.raises(InvalidTransition), write_transaction(engine) as conn:
        cancel_in(conn, job.job_id)
    set_state(engine, job.job_id, "COMPLETED")
    with pytest.raises(InvalidTransition), write_transaction(engine) as conn:
        requeue_in(conn, job.job_id)


def test_the_global_unique_key_stays_the_structural_guard(engine):
    ensure(engine)
    now = utcnow()
    with pytest.raises(IntegrityError), write_transaction(engine) as conn:
        conn.execute(insert(_jobs).values(
            id=new_ulid(), stage=STAGE, resource_class="CPU", state="QUEUED", priority=0,
            idempotency_key=family.key(PK, 0), payload={"producer_key": PK}, attempts=0, max_attempts=4,
            next_attempt_at=now, created_at=now, updated_at=now))


@pytest.mark.parametrize("prior", [None, "CANCELLED", "FAILED"])
def test_concurrent_requests_leave_exactly_one_live_job(engine, migrated, prior):
    if prior is not None:
        set_state(engine, ensure(engine).job_id, prior)
    engines = [make_engine(migrated.db_url) for _ in range(4)]
    barrier = threading.Barrier(len(engines))

    def request(e) -> family.Ensured:
        barrier.wait(timeout=10)
        return ensure(e)

    try:
        with ThreadPoolExecutor(max_workers=len(engines)) as pool:
            futures = [pool.submit(request, e) for e in engines]
            results = [f.result(timeout=30) for f in futures]                  # a failed request re-raises here
    finally:
        for e in engines:
            e.dispose()
    live = [r for r in generations(engine) if JobState(r["state"]) in family.LIVE]
    assert len(live) == 1 and {r.job_id for r in results} == {live[0]["id"]}
    changed = [r.action for r in results if r.action != "EXISTING"]
    assert len(changed) == 1                                                        # one created / requeued, the rest deduplicated
