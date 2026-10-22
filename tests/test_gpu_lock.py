from __future__ import annotations

import subprocess
import time
from datetime import timedelta

import pytest

from factory.backend.core.gpu import GpuInfo
from factory.backend.core.ids import utcnow
from factory.backend.core.process import current_identity
from factory.backend.workers.gpu_lock import GpuLock, GpuOwner, gpu_lock_status, sweep_gpu_locks
from factory.backend.workers.supervisor import worker_env, worker_python
from tests.helpers import hard_kill, wait_for, wait_until_dead

HOLDER = """
import sys, time
from factory.backend.core.process import current_identity
from factory.backend.database.base import make_engine
from factory.backend.settings import get_settings
from factory.backend.workers.gpu_lock import GpuLock, GpuOwner
s = get_settings()
lock = GpuLock(s, make_engine(s.db_url), vram_query=lambda: None)
me = current_identity()
out = lock.acquire(GpuOwner("holder", me.pid, me.create_time, "job-holder", "diag", 0), timeout_s=10)
print("LOCKED" if out.acquired else "BUSY", flush=True)
time.sleep(600)
"""


def owner(job: str = "job-1", vram: int = 0) -> GpuOwner:
    me = current_identity()
    return GpuOwner("w-test", me.pid, me.create_time, job, "diag.gpu_hold", vram)


def row(engine, name):
    return next(r for r in gpu_lock_status(engine) if r["lock_name"] == name)


@pytest.fixture
def holder(fast):
    """A separate process that takes the GPU lock and keeps it."""
    proc = subprocess.Popen([worker_python(), "-c", HOLDER], stdout=subprocess.PIPE, env=worker_env(fast))
    assert proc.stdout.readline().strip() == b"LOCKED"
    yield proc
    proc.kill()
    proc.wait()


def test_acquire_release_lifecycle(fast, fast_engine):
    lock = GpuLock(fast, fast_engine, vram_query=lambda: None)
    outcome = lock.acquire(owner(), timeout_s=1)
    assert outcome.acquired and not outcome.recovered_from_dead_owner
    r = row(fast_engine, fast.gpu_lock_name)
    assert r["state"] == "LOCKED" and r["job_id"] == "job-1"
    lock.release()
    assert row(fast_engine, fast.gpu_lock_name)["state"] == "RECOVERING"
    sweep_gpu_locks(fast, fast_engine, now=utcnow() + timedelta(seconds=1))
    assert row(fast_engine, fast.gpu_lock_name)["state"] == "AVAILABLE"
    assert lock.acquire(owner("job-2"), timeout_s=1).acquired     # usable again after release
    lock.close()


def test_not_enough_vram_is_refused_and_releases_the_mutex(fast, fast_engine):
    low = GpuInfo("RTX 3060 Laptop", "616.92", 6144, 5800, 344)
    lock = GpuLock(fast, fast_engine, vram_query=lambda: low)
    outcome = lock.acquire(owner(vram=2000), timeout_s=1)
    assert not outcome.acquired and "VRAM" in outcome.reason
    ok = GpuLock(fast, fast_engine, vram_query=lambda: None)
    assert ok.acquire(owner(), timeout_s=1).acquired
    ok.close()
    lock.close()


def test_second_process_waits_while_the_lock_is_held(fast, fast_engine, holder):
    lock = GpuLock(fast, fast_engine, vram_query=lambda: None)
    outcome = lock.acquire(owner(), timeout_s=0.3)
    assert not outcome.acquired and "busy" in outcome.reason
    lock.close()


def test_killed_owner_does_not_leave_the_lock_stuck(fast, fast_engine, holder):
    """Report section T: the OS frees the mutex; the registry recovers."""
    hard_kill(holder.pid)
    holder.wait()
    lock = GpuLock(fast, fast_engine, vram_query=lambda: None)
    outcome = lock.acquire(owner(), timeout_s=5)
    assert outcome.acquired and outcome.recovered_from_dead_owner
    assert row(fast_engine, fast.gpu_lock_name)["pid"] == current_identity().pid
    lock.close()


def test_sweep_marks_dead_owner_recovering_and_reports_hung_owner(fast, fast_engine, holder):
    now = utcnow()
    # Live owner whose heartbeat is older than gpu_stale_s: hung, the supervisor must kill it.
    hung = sweep_gpu_locks(fast, fast_engine, now=now + timedelta(seconds=10))
    assert [h.pid for h in hung] == [holder.pid]
    assert row(fast_engine, fast.gpu_lock_name)["state"] == "STALE"
    hard_kill(holder.pid)
    holder.wait()
    wait_until_dead(holder.pid, row(fast_engine, fast.gpu_lock_name)["process_create_time"],
                    what="killed GPU lock owner seen as dead")
    assert sweep_gpu_locks(fast, fast_engine) == []
    assert row(fast_engine, fast.gpu_lock_name)["state"] == "RECOVERING"
    wait_for(lambda: not sweep_gpu_locks(fast, fast_engine) and
             row(fast_engine, fast.gpu_lock_name)["state"] == "AVAILABLE", timeout=5)


# -- wait=False: the GPU readiness probe never blocks (S1.2c, DECISIONS S1.2c-PROBE-LOCK) --------------------------


def _never_sleep(seconds):
    raise AssertionError(f"a non-waiting acquire must not sleep ({seconds} s)")


def test_without_waiting_a_lock_held_by_another_process_is_refused_at_once(fast, fast_engine, holder):
    lock = GpuLock(fast, fast_engine, vram_query=lambda: None, sleep=_never_sleep)
    started = time.monotonic()
    outcome = lock.acquire(owner(), timeout_s=0.0, wait=False)
    assert not outcome.acquired and "busy" in outcome.reason and time.monotonic() - started < 2.0
    assert row(fast_engine, fast.gpu_lock_name)["pid"] == holder.pid          # the holder's registry row is untouched
    lock.close()


def test_without_waiting_a_lock_in_its_recovery_cooldown_is_refused_and_the_mutex_released(fast, fast_engine):
    slow = fast.model_copy(update={"gpu_cooldown_s": 60.0})
    first = GpuLock(slow, fast_engine, vram_query=lambda: None)
    assert first.acquire(owner(), timeout_s=1).acquired
    first.release()                                                              # RECOVERING for 60 s
    probe = GpuLock(slow, fast_engine, vram_query=lambda: None, sleep=_never_sleep)
    outcome = probe.acquire(owner("probe"), timeout_s=0.0, wait=False)
    assert not outcome.acquired and "recovering" in outcome.reason and not probe.held
    assert row(fast_engine, fast.gpu_lock_name)["state"] == "RECOVERING"
    sweep_gpu_locks(slow, fast_engine, now=utcnow() + timedelta(seconds=61))   # the cooldown is over
    again = GpuLock(slow, fast_engine, vram_query=lambda: None, sleep=_never_sleep)
    assert again.acquire(owner("probe"), timeout_s=0.0, wait=False).acquired   # the mutex was released
    again.close()
    probe.close()
    first.close()


def test_without_waiting_short_vram_is_read_once_and_refused(fast, fast_engine):
    reads = []

    def low():
        reads.append(1)
        return GpuInfo("RTX 3060 Laptop", "616.92", 6144, 5800, 344)

    lock = GpuLock(fast, fast_engine, vram_query=low, sleep=_never_sleep)
    outcome = lock.acquire(owner(vram=1024), timeout_s=0.0, wait=False)
    assert not outcome.acquired and "VRAM" in outcome.reason and reads == [1]
    lock.close()


def test_without_waiting_a_free_gpu_is_acquired_as_usual(fast, fast_engine):
    lock = GpuLock(fast, fast_engine, vram_query=lambda: None, sleep=_never_sleep)
    outcome = lock.acquire(GpuOwner("w-probe", current_identity().pid, current_identity().create_time, None,
                                    "gpu_probe", 1024), timeout_s=0.0, wait=False)
    assert outcome.acquired and row(fast_engine, fast.gpu_lock_name)["stage"] == "gpu_probe"
    lock.close()
    assert row(fast_engine, fast.gpu_lock_name)["state"] == "RECOVERING"
