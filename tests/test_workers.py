"""Worker, supervisor and fault-injection tests (report section AK, spec §155).

These start real worker processes. Timings come from the ``fast`` fixture.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import text

from factory.backend.core.atomic import tmp_path_for
from factory.backend.core.ids import new_ulid
from factory.backend.database.base import make_engine, write_transaction
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue, JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.gpu_lock import gpu_lock_status
from factory.backend.workers.recovery import recover
from factory.backend.workers.registry import live_workers
from factory.backend.workers.runner import Worker
from factory.backend.workers import supervisor as supervisor_module
from factory.backend.workers.supervisor import Supervisor, worker_env, worker_python
from tests.helpers import hard_kill, pid_gone, read_marker, wait_for, wait_until_dead

CPU, GPU = ResourceClass.CPU, ResourceClass.GPU


def enqueue(queue: JobQueue, stage: str, rc: ResourceClass = CPU, **payload) -> str:
    max_attempts = payload.pop("max_attempts", 3)
    spec = JobSpec(stage=stage, resource_class=rc, payload=payload, idempotency_key=new_ulid(),
                   max_attempts=max_attempts)
    return queue.enqueue(spec).job_id


def state(queue: JobQueue, job_id: str) -> str:
    return queue.get(job_id)["state"]


@pytest.fixture
def queue(fast, fast_engine):
    return JobQueue(fast_engine, lease_ttl_s=fast.lease_ttl_s, retry_base_s=fast.retry_base_s,
                    retry_cap_s=fast.retry_cap_s)


@contextmanager
def running_supervisor(settings, engine):
    sup = Supervisor(settings, engine)
    stop = threading.Event()
    thread = threading.Thread(target=sup.run, args=(stop,), daemon=True)
    thread.start()
    try:
        yield sup
    finally:
        stop.set()
        thread.join(timeout=60)
        assert not thread.is_alive(), "supervisor did not shut down"


# -- worker loop, in process ------------------------------------------------------

def test_worker_records_results_and_failures(fast, fast_engine, queue):
    ok = enqueue(queue, "diag.noop")
    transient = enqueue(queue, "diag.fail", error_class="TRANSIENT", max_attempts=1)
    permanent = enqueue(queue, "diag.fail", error_class="PERMANENT")
    unknown = enqueue(queue, "no.such.stage")
    Worker(fast, fast_engine, CPU, idle_exit_s=0.5).run()
    assert queue.get(ok)["result"]["ok"] is True
    assert state(queue, transient) == "DEAD_LETTER"          # TRANSIENT, attempts exhausted
    assert state(queue, permanent) == "FAILED"               # PERMANENT: never retried
    assert state(queue, unknown) == "FAILED"
    assert "no handler" in queue.get(unknown)["last_error"]
    assert live_workers(fast_engine) == []                   # the worker de-registered itself


def test_lease_waits_for_a_busy_writer_instead_of_failing(fast, fast_engine, queue):
    """SQLITE_BUSY: BEGIN IMMEDIATE waits on busy_timeout while another writer holds the lock."""
    job = enqueue(queue, "diag.noop")
    holding, release = threading.Event(), threading.Event()

    def writer():
        other = make_engine(fast.db_url)
        with write_transaction(other) as conn:
            conn.execute(text("UPDATE jobs SET priority = priority"))
            holding.set()
            release.wait(5)
        other.dispose()

    t = threading.Thread(target=writer)
    t.start()
    holding.wait(5)
    threading.Timer(0.5, release.set).start()
    started = time.monotonic()
    lease = queue.lease("w", CPU)
    assert lease is not None and lease.job_id == job
    assert time.monotonic() - started >= 0.4
    t.join()


# -- supervisor and fault injection ------------------------------------------------

def test_supervisor_preserves_launcher_no_bytecode_flag(fast, fast_engine, monkeypatch):
    # Isolated Python ignores PYTHONDONTWRITEBYTECODE, even while importing encodings.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    with running_supervisor(fast, fast_engine) as sup:
        cpu = next(slot for slot in sup.slots if slot.kind == CPU)
        proc = wait_for(lambda: cpu.proc, what="CPU worker launch")
        assert proc.args[1:4] == ["-B", "-m", "factory.backend.workers.runner"]


def test_supervisor_runs_cpu_and_gpu_jobs(fast, fast_engine, queue):
    cpu_jobs = [enqueue(queue, "diag.noop", n=i) for i in range(3)]
    gpu_job = enqueue(queue, "diag.gpu_hold", GPU, seconds=0.1)
    with running_supervisor(fast, fast_engine) as sup:
        wait_for(lambda: all(state(queue, j) == "COMPLETED" for j in [*cpu_jobs, gpu_job]), what="jobs")
        # spec §49: the GPU worker exits after its single job.
        wait_for(lambda: sup.gpu_slot.proc is None, what="GPU worker exit")
    assert live_workers(fast_engine) == []


def test_killed_worker_mid_job_is_retried(fast, fast_engine, queue):
    job = enqueue(queue, "diag.sleep", seconds=1.0)
    with running_supervisor(fast, fast_engine):
        first = wait_for(lambda: read_marker(fast.temp_dir, job), what="job start")
        hard_kill(first["pid"])
        wait_for(lambda: state(queue, job) == "COMPLETED", what="retry to complete")
    row = queue.get(job)
    assert row["attempts"] == 2 and row["result"]["attempt"] == 2
    assert row["result"]["pid"] != first["pid"]


@pytest.mark.parametrize("kind", [CPU, GPU], ids=["cpu", "gpu"])
def test_worker_exit_between_reap_and_spawn_preserves_container_and_backoff(fast, fast_engine, monkeypatch, kind):
    fast.cpu_workers = int(kind == CPU)
    fast.gpu_enabled = kind == GPU
    sup = Supervisor(fast, fast_engine)
    slot, = sup._all_slots()
    monkeypatch.setattr(sup.probe, "maybe_start", lambda: False)
    monkeypatch.setattr(sup, "_gpu_work_ready", lambda: True)  # keep demand across the GPU worker's death
    sup.start()
    with ExitStack() as cleanup:
        try:
            sup.tick()
            old, container = slot.proc, slot.container
            assert old is not None and container is not None and old.stdin is not None and slot.stderr is not None
            # Keep the original handles recoverable even when the buggy code overwrites the slot.
            cleanup.callback(container.close)
            cleanup.callback(old.stdin.close)
            cleanup.callback(slot.stderr.close)
            close = Mock(wraps=container.close)
            monkeypatch.setattr(container, "close", close)

            def crash_after_reap():
                old.kill()
                assert old.wait(timeout=10) != 0

            now = 100.0
            with monkeypatch.context() as clock:
                clock.setattr(supervisor_module, "time", SimpleNamespace(monotonic=lambda: now))
                with monkeypatch.context() as fault:
                    fault.setattr(sup.watchdog, "tick", crash_after_reap)
                    sup.tick()
                assert slot.proc is old and slot.container is container
                close.assert_not_called()

                sup.tick()
                close.assert_called_once_with()
                assert slot.proc is None and slot.container is None
                assert slot.failures == 1 and slot.next_spawn_at == now + 2

                now = 101.99
                sup.tick()
                assert slot.proc is None

                now = 102.0
                sup.tick()
                assert slot.proc is not None and slot.proc is not old and slot.running
                assert slot.container is not None and slot.container is not container
                close.assert_called_once_with()
        finally:
            sup.shutdown(grace_s=0)


def test_killed_worker_does_not_leave_its_child_running(fast, fast_engine, queue):
    """Spec §55: the worker's container is closed, so its ffmpeg stand-in dies too."""
    job = enqueue(queue, "diag.spawn_child", seconds=600, max_attempts=1)
    with running_supervisor(fast, fast_engine):
        marker = wait_for(lambda: read_marker(fast.temp_dir, job), what="child start")
        assert not pid_gone(marker["child_pid"])
        hard_kill(marker["pid"])
        wait_for(lambda: pid_gone(marker["child_pid"]), timeout=15, what="orphan child killed")
        wait_for(lambda: state(queue, job) == "DEAD_LETTER", what="job reclaimed")


def test_killed_gpu_owner_frees_the_gpu_for_the_next_job(fast, fast_engine, queue):
    stuck = enqueue(queue, "diag.gpu_hold", GPU, seconds=600, max_attempts=1)
    with running_supervisor(fast, fast_engine):
        marker = wait_for(lambda: read_marker(fast.temp_dir, stuck), what="GPU job start")
        lock = next(r for r in gpu_lock_status(fast_engine) if r["lock_name"] == fast.gpu_lock_name)
        assert lock["state"] == "LOCKED" and lock["pid"] == marker["pid"]
        hard_kill(marker["pid"])
        wait_for(lambda: state(queue, stuck) == "DEAD_LETTER", what="stuck job reclaimed")
        after = enqueue(queue, "diag.gpu_hold", GPU, seconds=0.1)
        wait_for(lambda: state(queue, after) == "COMPLETED", what="next GPU job")


def test_kill_switch_with_cancel_active_preserves_the_job(fast, fast_engine, queue):
    job = enqueue(queue, "diag.sleep", seconds=600)
    with running_supervisor(fast, fast_engine) as sup:
        marker = wait_for(lambda: read_marker(fast.temp_dir, job), what="job start")
        set_kill_switch(fast_engine, True, actor="test", reason="STOP ALL", cancel_active=True)
        wait_for(lambda: pid_gone(marker["pid"]), what="worker terminated")
        wait_for(lambda: state(queue, job) == "RETRY_SCHEDULED", what="job back in the queue")
        assert queue.get(job)["attempts"] == 0                  # stopped on purpose: attempt given back
        assert [slot.failures for slot in sup.slots] == [0] * len(sup.slots)   # not a crash: no restart backoff
        time.sleep(1.0)
        assert sup.worker_pids() == {}                       # nothing respawned while engaged
        assert state(queue, job) == "RETRY_SCHEDULED"
        queue.cancel(job)
        set_kill_switch(fast_engine, False, actor="test")
        wait_for(lambda: sup.worker_pids(), what="workers back after release")


@pytest.mark.parametrize("stop", ["kill switch", "shutdown"])
def test_stopped_worker_that_still_looks_alive_keeps_its_attempt(fast, fast_engine, queue, monkeypatch, stop):
    """Windows can list a PID for a moment after the process has exited.

    Simulate that window: is_alive() keeps saying True for the stopped worker.
    The supervisor saw the exit itself, so the job must still come back
    without losing an attempt and without a crash backoff.
    """
    monkeypatch.setattr(supervisor_module, "is_alive", lambda *args, **kwargs: True)
    fast.shutdown_grace_s = 0.5
    job = enqueue(queue, "diag.sleep", seconds=600)
    with running_supervisor(fast, fast_engine):
        marker = wait_for(lambda: read_marker(fast.temp_dir, job), what="job start")
        if stop == "kill switch":
            set_kill_switch(fast_engine, True, actor="test", reason="STOP ALL", cancel_active=True)
            wait_for(lambda: state(queue, job) == "RETRY_SCHEDULED", what="job back in the queue")
    assert pid_gone(marker["pid"])
    row = queue.get(job)
    assert row["state"] == "RETRY_SCHEDULED" and row["attempts"] == 0
    assert row["next_attempt_at"] <= row["updated_at"]               # no crash backoff
    assert "stopped by the factory" in row["last_error"]
    assert live_workers(fast_engine) == []
    with fast_engine.connect() as conn:
        worker_state = conn.execute(text("SELECT state FROM workers WHERE pid = :pid"), {"pid": marker["pid"]}).scalar()
    assert worker_state == "STOPPED"                                # not DEAD: the factory stopped it


def test_shutdown_reaches_own_worker_registering_after_first_stop(fast, fast_engine, monkeypatch):
    """The child can still be importing when the desktop window closes."""
    from factory.backend.core.process import current_identity
    from factory.backend.workers import registry

    sup = Supervisor(fast, fast_engine)
    identity = current_identity()
    request = registry.request_stop
    registered = {}

    def late(engine, worker_uuids=None):
        count = request(engine, worker_uuids)
        if not registered:
            assert count == 0
            # Recycled PID must not be included by subsequent stop requests.
            other = supervisor_module.ProcessIdentity(identity.pid, identity.create_time - 60)
            registered["other"] = registry.register_worker(engine, CPU.value, other)
            registered["own"] = registry.register_worker(engine, CPU.value, identity)
        return count

    def poll():
        if registered and registry.beat(fast_engine, registered["own"]):
            return 0
        return None

    monkeypatch.setattr(registry, "request_stop", late)
    monkeypatch.setattr(sup, "terminate_workers", lambda reason: pytest.fail(reason))
    sup.slots[0].proc = SimpleNamespace(pid=identity.pid, poll=poll, returncode=0, stdin=None)
    sup.shutdown(grace_s=1.5)
    assert registry.beat(fast_engine, registered["own"])
    assert not registry.beat(fast_engine, registered["other"])
    assert sup.slots[0].proc is None


def test_safe_shutdown_terminates_workers_and_reclaims_leases(fast, fast_engine, queue):
    fast.shutdown_grace_s = 0.5
    job = enqueue(queue, "diag.sleep", seconds=600)
    with running_supervisor(fast, fast_engine):
        marker = wait_for(lambda: read_marker(fast.temp_dir, job), what="job start")
    assert pid_gone(marker["pid"])
    assert state(queue, job) == "RETRY_SCHEDULED"
    assert queue.get(job)["attempts"] == 0
    assert live_workers(fast_engine) == []


def test_killing_the_supervisor_kills_workers_and_children(fast, fast_engine, queue):
    """Windows: kill-on-close Job Objects. POSIX: PR_SET_PDEATHSIG covers the worker only."""
    job = enqueue(queue, "diag.spawn_child", seconds=600)
    sup = subprocess.Popen([worker_python(), "-m", "factory.cli", "supervise"], env=worker_env(fast),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    marker = None
    try:
        marker = wait_for(lambda: read_marker(fast.temp_dir, job), what="child start")
        hard_kill(sup.pid)
        sup.wait()
        if sys.platform == "win32" or sys.platform.startswith("linux"):
            wait_for(lambda: pid_gone(marker["pid"]), timeout=15, what="worker killed with the supervisor")
        if sys.platform == "win32":
            wait_for(lambda: pid_gone(marker["child_pid"]), timeout=15, what="child killed with the supervisor")
    finally:
        sup.kill()
        if marker:
            hard_kill(marker["pid"])
            hard_kill(marker["child_pid"])
    # The next start recovers the lease of the dead worker.
    report = recover(fast, fast_engine, remove_tmp=True)
    assert job in report.reclaimed_jobs


def test_startup_recovery_removes_orphan_tmp_files_only(fast, fast_engine, queue):
    finished = enqueue(queue, "diag.noop")
    running = enqueue(queue, "diag.noop", n=2)
    Worker(fast, fast_engine, CPU, max_jobs=1).run()            # completes `finished`
    lease = queue.lease("w-alive", CPU)
    assert lease.job_id == running
    queue.start(lease)
    orphan = tmp_path_for(fast.temp_dir / finished / "clip.mp4")
    keep = tmp_path_for(fast.temp_dir / running / "clip.mp4")
    for path in (orphan, keep):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"half")
    report = recover(fast, fast_engine, remove_tmp=True)
    assert report.tmp_files_removed == 1
    assert not orphan.exists() and keep.exists()


def test_recovery_detects_dead_worker_by_pid_and_create_time(fast, fast_engine, queue):
    job = enqueue(queue, "diag.noop")
    proc = subprocess.Popen([worker_python(), "-c", "import time; time.sleep(60)"], env=worker_env(fast))
    try:
        from factory.backend.core.process import identify
        from factory.backend.workers.registry import register_worker

        identity = identify(proc.pid)
        uuid = register_worker(fast_engine, "CPU", identity)
        lease = queue.lease(uuid, CPU)
        assert lease.job_id == job
        assert recover(fast, fast_engine, remove_tmp=False).reclaimed_jobs == []    # alive: kept
        proc.kill()
        proc.wait()
        wait_until_dead(identity.pid, identity.create_time, what="killed worker seen as dead")
        report = recover(fast, fast_engine, remove_tmp=False)
        assert report.dead_workers == [uuid] and report.reclaimed_jobs == [job]
    finally:
        proc.kill()
