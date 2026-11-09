"""S2.2A orphan sweep (DECISIONS S2.2-SWEEP, S2-EDITDOC-15 amendment 1) on a real COMPLETED S1 run and real queue leases:
a held S2 job protects the unreferenced files of its terminal run until it commits or loses its lease, an orphan of a
finished S2 job goes after the lease timeout, and S2 attempt directories are judged like S1 ones. The S2 worker's own
delayed-commit race runs on the real render in ``test_s2_approval_render.py``."""

from __future__ import annotations

import os
import time
from pathlib import Path

from review_helpers import completed_run, run_snapshot
from sqlalchemy import exists, insert, select
from test_pipeline_prepare import env as _prepare_env

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job
from factory.backend.jobs.fence import HELD_STATES
from factory.backend.jobs.queue import JobQueue, JobSpec, Lease, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import maintenance
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import family

prepare_env = _prepare_env
STAGE = "s2.approval_render"
PK = "d" * 64
_jobs, _art = Job.__table__, Artifact.__table__


def age(path: Path, seconds: float) -> None:
    t = time.time() - seconds
    os.utime(path, (t, t))


def held_s2_job(engine, run_id: str, account_id: str) -> Lease:
    """A leased, started S2 render job of the run, as the CPU worker holds it."""
    with write_transaction(engine) as conn:
        job = enqueue_in(conn, JobSpec(stage=STAGE, resource_class=ResourceClass.CPU, payload={"producer_key": PK},
                                       priority=10, idempotency_key=family.key(PK, 0), pipeline_id=run_id,
                                       account_id=account_id))
    queue = JobQueue(engine)
    lease = queue.lease("W" * 26, ResourceClass.CPU)
    assert lease is not None and lease.job_id == job.job_id
    queue.start(lease)
    return lease


def moved_master(env, run_id: str, *, age_s: float) -> tuple[str, Path]:
    """A master file moved into the run directory whose row is not committed yet."""
    settings, _engine, account_id = env
    paths = MediaPaths(settings.media_dir)
    rel = paths.run_rel_path(run_id, new_ulid(), ".mp4")
    path = paths.resolve_rel(account_id, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"an approval master")
    age(path, age_s)
    return rel, path


def fenced_insert(engine, lease: Lease, account_id: str, run_id: str, item_id: str, rel: str) -> None:
    """The S2.2-FENCE commit shape: the row goes in only while this lease still holds the job."""
    now = utcnow()
    with write_transaction(engine) as conn:
        assert conn.execute(select(exists().where(_jobs.c.id == lease.job_id, _jobs.c.lease_token == lease.token,
                                                  _jobs.c.state.in_(HELD_STATES)))).scalar()
        conn.execute(insert(_art).values(
            id=Path(rel).stem, account_id=account_id, pipeline_run_id=run_id, content_item_id=item_id,
            artifact_class="APPROVAL_RENDER", state="COMPLETE", producer_key=PK, rel_path=rel, sha256="e" * 64,
            size_bytes=18, media_type="video/mp4", time_domain="FINAL", producer={"tool": "test"}, media_info={},
            retention_class="KEEP_WITH_RUN", created_at=now, updated_at=now, version=1))


def test_a_held_s2_job_keeps_its_terminal_runs_moved_master_through_a_delayed_commit(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, items = completed_run(prepare_env)
    before = run_snapshot(engine, run_id)
    assert before["state"] == "COMPLETED"
    lease = held_s2_job(engine, run_id, account_id)
    rel, final = moved_master(prepare_env, run_id, age_s=10 * settings.lease_ttl_s)   # the commit is long delayed
    maintenance.run_once(settings, engine)
    assert final.exists()                                                     # the held job may still commit it
    fenced_insert(engine, lease, account_id, run_id, items[0]["id"], rel)
    JobQueue(engine).complete(lease, {"artifact_id": Path(rel).stem})
    maintenance.run_once(settings, engine)
    assert final.exists()                                                     # referenced: never an orphan
    assert run_snapshot(engine, run_id) == before                             # the S1 run is untouched


def test_an_orphan_of_a_finished_s2_job_goes_after_the_lease_timeout(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, _items = completed_run(prepare_env)
    lease = held_s2_job(engine, run_id, account_id)
    _rel, orphan = moved_master(prepare_env, run_id, age_s=0)
    JobQueue(engine).complete(lease, {"skipped": "lost the race"})            # finished without committing it
    maintenance.run_once(settings, engine)
    assert orphan.exists()                                                    # younger than the lease timeout
    age(orphan, settings.lease_ttl_s + 5)
    maintenance.run_once(settings, engine)
    assert not orphan.exists()


def test_a_reclaimed_lease_ends_the_protection(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, _items = completed_run(prepare_env)
    lease = held_s2_job(engine, run_id, account_id)
    _rel, orphan = moved_master(prepare_env, run_id, age_s=10 * settings.lease_ttl_s)
    maintenance.run_once(settings, engine)
    assert orphan.exists()
    assert JobQueue(engine).reclaim_owned_by(lease.worker_uuid, reason="test: the worker died") == [lease.job_id]
    maintenance.run_once(settings, engine)                                    # RETRY_SCHEDULED holds nothing
    assert not orphan.exists()


def test_s2_attempt_directories_are_judged_like_s1_ones(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, _items = completed_run(prepare_env)
    lease = held_s2_job(engine, run_id, account_id)
    base = settings.temp_dir / lease.job_id
    live, stale = base / lease.token[:8], base / "OLDTOKEN"
    for d in (live, stale):
        d.mkdir(parents=True)
        (d / "master.mp4").write_bytes(b"x")
        age(d, 3600)
    unjudged = settings.temp_dir / new_ulid() / "SOMETOKN"                     # a job unknown to the database
    unjudged.mkdir(parents=True)
    age(unjudged, 3600)
    maintenance.run_once(settings, engine)
    assert live.exists() and not stale.exists() and unjudged.exists()
    JobQueue(engine).complete(lease, {})
    maintenance.run_once(settings, engine)
    assert not base.exists()
