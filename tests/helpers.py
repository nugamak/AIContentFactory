from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil

from factory.backend.core.process import is_alive


def wait_for(predicate: Callable[[], Any], timeout: float = 30.0, interval: float = 0.05, what: str = "") -> Any:
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out after {timeout}s waiting for {what or predicate}")
        time.sleep(interval)


def wait_until_dead(pid: int, create_time: float, *, timeout: float = 10.0, what: str = "") -> None:
    """Wait, bounded, until is_alive() reports an exited process as dead.

    Windows may still list a PID for a moment after the process has exited
    (psutil's own Process.wait() polls for this), so is_alive() right after
    kill() and wait() can briefly say True.
    """
    wait_for(lambda: not is_alive(pid, create_time), timeout=timeout, what=what or f"PID {pid} seen as dead")


def read_marker(temp_dir: Path, job_id: str) -> dict[str, Any] | None:
    """The job's marker, or None while it is not readable yet (a polling helper for wait_for).

    The marker is written atomically (write_atomic: .tmp then os.replace). On Windows a file that was
    just replaced can refuse to open for a moment (PermissionError, e.g. while a scanner holds it).
    A failure that does not go away still fails the test through wait_for's timeout.
    """
    path = temp_dir / job_id / "marker.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, PermissionError, json.JSONDecodeError):
        return None


def pid_gone(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def hard_kill(pid: int) -> None:
    try:
        psutil.Process(pid).kill()
    except psutil.NoSuchProcess:
        pass


def hold_run_job(engine: Any, run_id: str, *, worker: str = "w-test") -> str:
    """The lease token of a discovery run's job: the token it already holds, else lease it through the queue.

    Tests that run the Executor directly use this so the run fence (P5-FENCE) sees a real held lease.
    """
    from sqlalchemy import select

    from factory.backend.database.models import DiscoveryRun, Job
    from factory.backend.jobs.queue import JobQueue
    from factory.backend.jobs.states import ResourceClass

    runs, jobs = DiscoveryRun.__table__, Job.__table__
    with engine.connect() as conn:
        job = conn.execute(select(jobs.c.id, jobs.c.lease_token, jobs.c.state).join(
            runs, runs.c.job_id == jobs.c.id).where(runs.c.id == run_id)).one()
    if job.lease_token and job.state in ("LEASED", "RUNNING"):
        return job.lease_token
    lease = JobQueue(engine).lease(worker, ResourceClass.NET)
    assert lease is not None and lease.job_id == job.id, "the run's job was not the next NET job"
    return lease.token


def take_over_job(engine: Any, *, release_worker: str | None = None, worker: str = "w-B") -> Any:
    """Another worker takes the NET job a worker held: reclaimed past its expiry, or (``release_worker``) handed back.

    ``release_worker`` gives the attempt back (``release_owned_by``), so the new lease has the SAME attempt number.
    Returns the new Lease. The caller's old lease token no longer matches the job.
    """
    from datetime import timedelta

    from factory.backend.core.ids import utcnow
    from factory.backend.jobs.queue import JobQueue
    from factory.backend.jobs.states import ResourceClass

    queue = JobQueue(engine)
    later = utcnow() + timedelta(hours=1)
    if release_worker is not None:
        assert queue.release_owned_by(release_worker, reason="test: stopped on purpose", now=later)
    else:
        assert queue.reclaim_expired(now=later)
    lease = queue.lease(worker, ResourceClass.NET, now=later + timedelta(hours=1))
    assert lease is not None
    return lease
