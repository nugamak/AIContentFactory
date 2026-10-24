"""S1.2c-B B2: GPU admission and fallback (DECISIONS S1.2c-B-ADMISSION, S1.2c-B-TAINT).

The admission and taint decisions are pure and tested row by row; the taint rows are then produced by the real queue
operations that write each previous outcome (watchdog, recovery, factory stop, deferral, a handler's transient
error), and the GPU lock reports a machine-readable outcome code with the free-VRAM figure it judged on."""

from __future__ import annotations

from datetime import timedelta

import pytest

from asr_helpers import config
from factory.backend.asr import device as dev
from factory.backend.asr.config import AsrConfig
from factory.backend.core.gpu import GpuInfo
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import current_identity
from factory.backend.jobs.queue import JobQueue, JobSpec, Lease
from factory.backend.jobs.retry import TransientJobError
from factory.backend.jobs.states import ErrorClass, ResourceClass
from factory.backend.pipeline.transition import job_outcome_marker
from factory.backend.workers import context as ctx_mod
from factory.backend.workers import gpu_lock
from factory.backend.workers.asr_runtime import ASR_STALLED, marker, worker_stopped_prefixes
from factory.backend.workers.context import JobContext, ResourceUnavailable

CFG = config()
MARGIN = 512
TURBO, SMALL, CPU = "GPU_TURBO_FP16", "GPU_SMALL_FP16", "CPU_SMALL_INT8"
A, R, D = dev.Admit.LOAD, dev.Admit.REPIN, dev.Admit.DEFER


# -- the admission decision table --------------------------------------------------------------------------------


@pytest.mark.parametrize("profile,lock,free,expected", [
    (TURBO, "BUSY", 6000, (D, None, "GPU_BUSY")),                       # another holder: wait, the GPU is healthy
    (TURBO, "RECOVERING", 6000, (D, None, "GPU_RECOVERING")),
    (TURBO, "ACQUIRED", None, (D, None, "VRAM_UNKNOWN")),               # never load on faith (S1.2c-SYSMEM)
    (TURBO, "VRAM_LOW", None, (D, None, "VRAM_UNKNOWN")),
    (TURBO, "ACQUIRED", 3072, (A, TURBO, "")),                          # 2560 + 512, exactly enough
    (TURBO, "ACQUIRED", 5600, (A, TURBO, "")),
    (TURBO, "VRAM_LOW", 3071, (R, SMALL, "GPU_VRAM_LOW")),              # the GPU fallback fits
    (TURBO, "VRAM_LOW", 1536, (R, SMALL, "GPU_VRAM_LOW")),              # 1024 + 512
    (TURBO, "VRAM_LOW", 1535, (R, CPU, "GPU_VRAM_LOW")),                # no GPU profile fits: the CPU profile
    (TURBO, "ACQUIRED", 3000, (R, SMALL, "GPU_VRAM_LOW")),              # admitted by an older estimate: still not loaded
    (SMALL, "ACQUIRED", 1536, (A, SMALL, "")),
    (SMALL, "VRAM_LOW", 1000, (R, CPU, "GPU_VRAM_LOW")),
    (SMALL, "BUSY", 0, (D, None, "GPU_BUSY")),
])
def test_the_admission_decision_table(profile, lock, free, expected):
    got = dev.admit_gpu(CFG, profile, lock=lock, free_vram_mb=free, margin_mb=MARGIN)
    assert (got.action, got.profile, got.reason) == expected


def test_a_chain_without_any_fallback_that_fits_waits():
    raw = CFG.model_dump()
    raw["profiles"]["GPU_SMALL_FP16"]["fallback"] = None              # GPU-only chain: turbo -> small
    gpu_only = AsrConfig.model_validate(raw)
    got = dev.admit_gpu(gpu_only, TURBO, lock="VRAM_LOW", free_vram_mb=500, margin_mb=MARGIN)
    assert (got.action, got.reason) == (D, "VRAM_LOW")


def test_admission_refuses_a_cpu_profile_and_an_unknown_lock_outcome():
    with pytest.raises(ValueError, match="not a GPU profile"):
        dev.admit_gpu(CFG, CPU, lock="ACQUIRED", free_vram_mb=9999, margin_mb=MARGIN)
    with pytest.raises(ValueError, match="unknown GPU lock outcome"):
        dev.admit_gpu(CFG, TURBO, lock="MAYBE", free_vram_mb=9999, margin_mb=MARGIN)


def test_admission_reads_the_lock_codes_the_lock_writes():
    assert (dev.LOCK_ACQUIRED, dev.LOCK_BUSY, dev.LOCK_RECOVERING, dev.LOCK_VRAM_LOW) == \
        (gpu_lock.ACQUIRED, gpu_lock.BUSY, gpu_lock.RECOVERING, gpu_lock.VRAM_LOW)


# -- the previous-outcome taint table (pure) -------------------------------------------------------------------------


@pytest.mark.parametrize("last_error,reason", [
    (None, None),                                                            # a first attempt
    ("ASR_STALLED: STALL_LIMIT; basis PROGRESS; last progress x", "GPU_ATTEMPT_STALLED"),
    ("WORKER_STOPPED: worker process 4242 is gone", "GPU_ATTEMPT_LOST"),
    ("WORKER_STOPPED: lease expired: worker stopped sending heartbeats", "GPU_ATTEMPT_LOST"),
    ("worker stopped by the factory: shutdown grace period over", None),     # stop is not a crash
    ("GPU is busy with another job", None),                                  # a deferral
    ("not enough free VRAM: 1000 MiB free, 3072 MiB needed", None),
    ("TransientJobError: no room for the transcript", None),                 # DISK_FULL's one transient retry
    ("TransientJobError: an output file is locked", None),
    ("TransientJobError: ASR_STALLED inside a message is not a marker", None),
    ("GPU_DISABLED: no usable GPU for 600 s", None),                         # such a job is CANCELLED, never leased
])
def test_the_taint_decision_table(last_error, reason):
    assert dev.gpu_taint(job_outcome_marker(last_error)) == reason


# -- the same rows, written by the real queue operations ------------------------------------------------------------


def _gpu_job(engine) -> tuple[JobQueue, Lease]:
    queue = JobQueue(engine, retry_base_s=0.0, retry_cap_s=0.0)
    queue.enqueue(JobSpec(stage="s1.transcribe", resource_class=ResourceClass.GPU, payload={"run_id": "R" * 26},
                          idempotency_key=new_ulid(), est_vram_mb=2560))
    lease = queue.lease("W" * 26, ResourceClass.GPU)
    queue.start(lease)
    return queue, lease


def _next_attempt(queue: JobQueue, engine) -> tuple[Lease, str | None]:
    lease = queue.lease("V" * 26, ResourceClass.GPU, now=utcnow() + timedelta(hours=2))   # past any backoff
    assert lease is not None
    row = queue.get(lease.job_id)
    return lease, dev.gpu_taint(job_outcome_marker(row["last_error"]))


def test_a_stall_killed_by_the_watchdog_taints_the_next_gpu_attempt(fast, fast_engine):
    queue, lease = _gpu_job(fast_engine)
    queue.fail(lease, marker(ASR_STALLED, "STALL_LIMIT; basis PROGRESS"), error_class=ErrorClass.TRANSIENT)  # watchdog
    again, taint = _next_attempt(queue, fast_engine)
    assert (again.attempt, taint) == (2, "GPU_ATTEMPT_STALLED")


@pytest.mark.parametrize("how", ["dead_worker", "expired_lease"])
def test_a_lost_worker_taints_the_next_gpu_attempt(fast, fast_engine, how):
    queue, lease = _gpu_job(fast_engine)
    if how == "dead_worker":                                                  # recovery: the worker process is gone
        queue.reclaim_owned_by(lease.worker_uuid, reason="worker process 1 is gone",
                               stage_prefixes=worker_stopped_prefixes())
    else:
        queue.reclaim_expired(now=utcnow() + timedelta(hours=1), stage_prefixes=worker_stopped_prefixes())
    assert _next_attempt(queue, fast_engine)[1] == "GPU_ATTEMPT_LOST"


def test_a_factory_stop_a_deferral_and_a_transient_error_do_not_taint(fast, fast_engine):
    queue, lease = _gpu_job(fast_engine)
    queue.release_owned_by(lease.worker_uuid, reason="worker stopped by the factory: shutdown grace period over")
    lease, taint = _next_attempt(queue, fast_engine)
    assert taint is None and lease.attempt == 1                               # the attempt was given back too
    queue.start(lease)
    queue.defer(lease, 0.0, reason="GPU is busy with another job")
    lease, taint = _next_attempt(queue, fast_engine)
    assert taint is None and lease.attempt == 1
    queue.start(lease)
    queue.fail(lease, TransientJobError("no room for the transcript"))        # DISK_FULL's transient retry
    lease, taint = _next_attempt(queue, fast_engine)
    assert taint is None and lease.attempt == 2                               # a counted attempt, still no taint


# -- the GPU lock's outcome codes and the bounded VRAM read -----------------------------------------------------------


def _owner(vram: int) -> gpu_lock.GpuOwner:
    me = current_identity()
    return gpu_lock.GpuOwner("w-test", me.pid, me.create_time, "job-1", "s1.transcribe", vram)


LOW = GpuInfo("RTX 3060 Laptop", "616.92", 6144, 5000, 1100)


def test_the_lock_reports_acquired_and_vram_low_with_the_figure_it_judged(fast, fast_engine):
    lock = gpu_lock.GpuLock(fast, fast_engine, vram_query=lambda: None)
    got = lock.acquire(_owner(2560), timeout_s=1)
    assert (got.acquired, got.code, got.gpu) == (True, gpu_lock.ACQUIRED, None)   # admitted without a figure
    lock.close()
    low = gpu_lock.GpuLock(fast.model_copy(update={"gpu_cooldown_s": 0.0}), fast_engine, vram_query=lambda: LOW)
    got = low.acquire(_owner(2560), timeout_s=1)
    assert (got.acquired, got.code, got.gpu) == (False, gpu_lock.VRAM_LOW, LOW)
    low.close()


def test_the_lock_reports_recovering_without_waiting(fast, fast_engine):
    slow = fast.model_copy(update={"gpu_cooldown_s": 60.0})
    first = gpu_lock.GpuLock(slow, fast_engine, vram_query=lambda: None)
    assert first.acquire(_owner(0), timeout_s=1).acquired
    first.release()
    got = gpu_lock.GpuLock(slow, fast_engine, vram_query=lambda: None).acquire(_owner(0), timeout_s=0.0, wait=False)
    assert (got.acquired, got.code) == (False, gpu_lock.RECOVERING)
    first.close()


def _context(settings, engine, est_vram_mb: int) -> JobContext:
    me = current_identity()
    lease = Lease(job_id="J" * 26, token="T" * 26, worker_uuid="W" * 26, stage="s1.transcribe", resource_class="GPU",
                  payload={}, attempt=1, max_attempts=4, expires_at=utcnow(), est_vram_mb=est_vram_mb)
    return JobContext(lease, settings, engine, "W" * 26, me)


def test_a_refused_gpu_names_its_code_and_figure_and_the_read_is_bounded(fast, fast_engine, monkeypatch):
    bounds = []

    def query(index=0, *, timeout_s=20.0):
        bounds.append(timeout_s)
        return LOW
    monkeypatch.setattr(ctx_mod, "query_gpu", query)
    ctx = _context(fast.model_copy(update={"gpu_cooldown_s": 0.0}), fast_engine, 2560)
    with pytest.raises(ResourceUnavailable) as refused:
        with ctx.gpu(timeout_s=1, vram_timeout_s=5.0):
            pytest.fail("a model must not be admitted on 1100 MiB")
    assert (refused.value.code, refused.value.gpu) == (gpu_lock.VRAM_LOW, LOW) and bounds and set(bounds) == {5.0}
    got = dev.admit_gpu(CFG, TURBO, lock=refused.value.code, free_vram_mb=refused.value.gpu.free_mb, margin_mb=MARGIN)
    assert (got.action, got.profile) == (R, CPU)                              # 1100 < 1536: no GPU profile fits
