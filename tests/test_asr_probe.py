"""S1.2c: the real GPU readiness probe (DECISIONS S1.2c-PROBE, S1.2c-PROBE-LOCK).

In-process tests drive ``probe_child`` with fake device / cuBLAS / CTranslate2 / numpy stand-ins; the subprocess
tests run the production child and the supervisor's scheduler against a GPU lock that another process holds.
None of them needs a GPU, the ASR runtime or the network."""

from __future__ import annotations

import importlib.util
import inspect
import io
import json
import math
import os
import socket
import subprocess
import sys
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from factory.backend.asr import gpu_runtime
from factory.backend.asr.backend import ModelInvalid, ModelNotPinned, ModelNotPrepared
from factory.backend.asr.device import parse_probe, probe_usable
from factory.backend.asr.models import LocalModel
from factory.backend.core import gpu as core_gpu
from factory.backend.core.gpu import DeviceQuery, GpuInfo
from factory.backend.core.ids import utcnow
from factory.backend.core.process import current_identity
from factory.backend.database.models import GpuLockRecord, SystemState
from factory.backend.jobs.control import read_state
from factory.backend.settings import Settings
from factory.backend.workers import gpu_probe, probe_child
from factory.backend.workers.gpu_lock import GpuLock, GpuOwner
from factory.backend.workers.supervisor import worker_env, worker_python
from test_gpu_lock import HOLDER
from test_pipeline_prepare import env  # noqa: F401  (env is a fixture)

DIAG = Path(__file__).resolve().parent / "probe_diag.py"
RTX = GpuInfo("NVIDIA GeForce RTX 3060 Laptop GPU", "616.92", 6144, 148, 5847, 0)
D_MODEL = 768


# -- stand-ins for the native runtime ------------------------------------------------------------------------------


class FakeArray:
    def __init__(self, shape, values) -> None:
        self.shape, self.values = shape, list(values)


class FakeNumpy:
    """Exactly the numpy surface ``probe_child.execute`` uses."""

    float32 = "float32"

    @staticmethod
    def zeros(shape, dtype):
        return FakeArray(shape, [0.0])

    @staticmethod
    def asarray(obj, dtype=None):
        return obj

    @staticmethod
    def isfinite(array):
        return SimpleNamespace(all=lambda: all(math.isfinite(v) for v in array.values))

    @staticmethod
    def any(array):
        return any(v != 0 for v in array.values)


def good_output():
    return FakeArray((1, 1500, D_MODEL), [0.25, -1.5, 3.0])


class FakeModel:
    def __init__(self, log, output, encode_error) -> None:
        self.log, self.output, self.encode_error, self.n_mels = log, output, encode_error, 80

    def encode(self, features, to_cpu):
        self.log.append(("encode", features.shape, to_cpu))
        if self.encode_error is not None:
            raise self.encode_error
        return self.output

    def __del__(self):
        self.log.append("destroyed")


class FakeCT2:
    __version__ = "4.8.3"

    def __init__(self, log, *, count=1, count_error=None, load_error=None, encode_error=None, output=None) -> None:
        self.log, self.count, self.count_error, self.load_error = log, count, count_error, load_error
        self.encode_error, self.output = encode_error, output if output is not None else good_output()
        self.models = SimpleNamespace(Whisper=self._whisper)
        self.StorageView = SimpleNamespace(from_array=lambda features: features)

    def get_cuda_device_count(self):
        self.log.append("count")
        if self.count_error is not None:
            raise self.count_error
        return self.count

    def _whisper(self, path, *, device, device_index, compute_type):
        self.log.append(("load", device, device_index, compute_type))
        if self.load_error is not None:
            raise self.load_error
        return FakeModel(self.log, self.output, self.encode_error)


@pytest.fixture
def child(fast, tmp_path, monkeypatch):
    """probe_child wired to stand-ins; ``log`` records every step in order. The GPU lock is the real one (a unique
    name per test). The probe builds that lock with its own bounded free-VRAM read (``query_gpu`` with
    VRAM_QUERY_TIMEOUT_S), so that read is stubbed and recorded here: the host GPU never decides a test."""
    log: list = []
    state = SimpleNamespace(log=log, settings=fast, device=DeviceQuery(True, RTX), runtime_error=None,
                            model_error=None, ct2=FakeCT2(log), import_error=None, vram=None, vram_reads=[],
                            device_timeouts=[])

    def vram(*args, **kwargs):
        state.vram_reads.append(kwargs)
        return state.vram

    def validate(role, pin, models_dir):
        log.append(("validate", role, pin.repo, models_dir))
        if state.model_error is not None:
            raise state.model_error
        return LocalModel(role, tmp_path / "small", pin.repo, pin.revision, {}, hashes_verified=True)

    def device(index, *, timeout_s):
        log.append("device")
        state.device_timeouts.append(timeout_s)
        return state.device

    def cublas():
        log.append("cublas")
        if state.runtime_error is not None:
            raise state.runtime_error
        return gpu_runtime.CublasRuntime(tmp_path, (), gpu_runtime.CUBLAS_VERSION)

    def runtime():
        log.append("import")
        if state.import_error is not None:
            raise probe_child.RuntimeImportFailed(state.import_error)
        return state.ct2, FakeNumpy

    monkeypatch.setattr(probe_child, "query_gpu", vram)
    monkeypatch.setattr(probe_child, "validate_local_model", validate)
    monkeypatch.setattr(probe_child, "query_device", device)
    monkeypatch.setattr(gpu_runtime, "prepare_cublas", cublas)
    monkeypatch.setattr(probe_child, "import_runtime", runtime)
    monkeypatch.setattr(probe_child, "_RETAINED", [])
    return state


def run(state) -> dict:
    doc = probe_child.probe(state.settings)
    assert set(doc) == {"ok", "error_code", "ctranslate2_version", "driver_version"}
    return doc


def health(doc) -> str:
    """The parent's verdict on the child's line (normalize + the allowlist), exactly as the supervisor sees it."""
    return gpu_probe.normalize((json.dumps(doc) + "\n").encode(), 0, utcnow()).health


def steps(log) -> list:
    return [entry if isinstance(entry, str) else entry[0] for entry in log]


def lock_row(engine) -> dict:
    with engine.connect() as conn:
        return dict(conn.execute(select(GpuLockRecord.__table__)).mappings().first())


def stored(engine) -> dict:
    with engine.connect() as conn:
        return read_state(conn, "asr.gpu_probe")


# -- the sequence -------------------------------------------------------------------------------------------------


def test_a_usable_gpu_is_proven_by_one_real_load_and_one_encode_after_the_runtime_is_ready(child, fast_engine):
    doc = run(child)
    assert doc == {"ok": True, "error_code": None, "ctranslate2_version": "4.8.3", "driver_version": "616.92"}
    assert health(doc) == "USABLE"
    assert steps(child.log) == ["validate", "device", "cublas", "import", "count", "load", "encode"]
    validate, load, encode = child.log[0], child.log[5], child.log[6]
    assert validate[1:3] == ("small", "Systran/faster-whisper-small") and validate[3] == child.settings.asr_models_dir
    assert load == ("load", "cuda", 0, "float16")                       # the probe profile GPU_SMALL_FP16
    assert encode == ("encode", (1, 80, 3000), True)                    # one 30 s window, copied back to the CPU
    row = lock_row(fast_engine)                                         # held for the attempt, released after it
    assert row["state"] == "RECOVERING" and row["stage"] == probe_child.PROBE_STAGE and row["job_id"] is None


@pytest.mark.parametrize("query,code,verdict", [
    (DeviceQuery(False), "CUDA_UNAVAILABLE", "DEFINITIVE_UNAVAILABLE"),   # no driver tool / "No devices were found"
    (DeviceQuery(None), "DEVICE_QUERY_FAILED", "UNKNOWN"),                # nvidia-smi could not tell
    (DeviceQuery(True, None), "DEVICE_QUERY_FAILED", "UNKNOWN"),
])
def test_the_device_answer_decides_before_any_runtime_is_touched(child, query, code, verdict):
    child.device = query
    doc = run(child)
    assert (doc["ok"], doc["error_code"], health(doc)) == (False, code, verdict)
    assert steps(child.log) == ["validate", "device"]                   # no cuBLAS, no CTranslate2, no CUDA call


def test_a_missing_cublas_runtime_is_cublas_missing_definitive_and_ctranslate2_is_never_imported(child):
    child.runtime_error = gpu_runtime.CublasMissing("not installed")
    doc = run(child)
    assert (doc["error_code"], health(doc), doc["driver_version"]) == ("CUBLAS_MISSING", "DEFINITIVE_UNAVAILABLE",
                                                                       "616.92")
    assert steps(child.log) == ["validate", "device", "cublas"]


@pytest.mark.parametrize("error", [gpu_runtime.CublasLoadFailed("x"), gpu_runtime.CublasSymbolMismatch("x"),
                                   gpu_runtime.CublasUntrusted("x"), gpu_runtime.GpuRuntimeUnsupported("x")])
def test_a_cublas_that_fails_to_load_or_mismatches_stays_unknown(child, error):
    child.runtime_error = error
    doc = run(child)
    assert (doc["ok"], doc["error_code"], health(doc)) == (False, error.code, "UNKNOWN")
    assert steps(child.log) == ["validate", "device", "cublas"]


@pytest.mark.parametrize("error", [ModelNotPrepared("x"), ModelInvalid("x"), ModelNotPinned("x")])
def test_without_a_valid_pinned_probe_model_nothing_runs_on_the_gpu_and_the_result_is_unknown(child, error):
    child.model_error = error
    doc = run(child)
    assert (doc["ok"], doc["error_code"], health(doc)) == (False, error.code, "UNKNOWN")
    assert steps(child.log) == ["validate"]


@pytest.mark.parametrize("code", ["CT2_NOT_INSTALLED", "CT2_VERSION_MISMATCH", "CT2_IMPORT_FAILED"])
def test_a_ctranslate2_that_is_missing_or_not_the_pinned_one_is_unknown_and_never_called(child, code):
    child.import_error = code
    doc = run(child)
    assert (doc["error_code"], health(doc)) == (code, "UNKNOWN")
    assert steps(child.log) == ["validate", "device", "cublas", "import"]


# -- one bounded attempt: after a failed GPU call there is no second one ---------------------------------------------


@pytest.mark.parametrize("ct2,code,done", [
    ({"count_error": RuntimeError("CUDA driver")}, "GPU_EXECUTION_FAILED", ["count"]),
    ({"count": 0}, "CUDA_DEVICE_NOT_VISIBLE", ["count"]),
    ({"load_error": RuntimeError("CUDA failed with error out of memory")}, "GPU_MODEL_LOAD_FAILED", ["count", "load"]),
    ({"encode_error": RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")}, "GPU_EXECUTION_FAILED",
     ["count", "load", "encode"]),
])
def test_after_a_failed_gpu_call_the_child_reports_and_makes_no_further_gpu_call(child, ct2, code, done):
    child.ct2 = FakeCT2(child.log, **ct2)
    doc = run(child)
    assert (doc["ok"], doc["error_code"], health(doc)) == (False, code, "UNKNOWN")
    assert steps(child.log)[4:] == done                                  # nothing after the failure: no retry
    assert "destroyed" not in child.log                                  # the loaded model is never torn down


def test_out_of_memory_is_never_trusted_as_a_definitive_answer(child):
    child.ct2 = FakeCT2(child.log, load_error=MemoryError("CUDA out of memory"))
    assert health(run(child)) == "UNKNOWN"


@pytest.mark.parametrize("output", [
    FakeArray((1, 1500, D_MODEL), [0.1, float("nan")]),
    FakeArray((1, 1500, D_MODEL), [float("inf")]),
    FakeArray((1, 1500, D_MODEL), [0.0, 0.0]),                          # all zeros: nothing was computed
    FakeArray((1, 1499, D_MODEL), [0.5]),                               # not one 30 s window
    FakeArray((2, 1500, D_MODEL), [0.5]),
    FakeArray((1500, D_MODEL), [0.5]),
    FakeArray((1, 1500, 0), [0.5]),
])
def test_a_malformed_or_non_finite_encoder_output_is_rejected(child, output):
    child.ct2 = FakeCT2(child.log, output=output)
    doc = run(child)
    assert (doc["ok"], doc["error_code"], health(doc)) == (False, "GPU_OUTPUT_INVALID", "UNKNOWN")
    assert steps(child.log).count("encode") == 1


def test_the_probe_itself_never_opens_a_network_connection(child, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("the GPU probe must never use the network")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    assert run(child)["ok"] is True


@pytest.mark.skipif(importlib.util.find_spec("numpy") is None, reason="needs numpy (the asr extra)")
@pytest.mark.parametrize("fill,ok", [(0.5, True), (float("nan"), False), (float("inf"), False), (0.0, False)])
def test_the_real_numpy_checks_reject_non_finite_and_empty_states(child, fill, ok):
    import numpy as np

    output = np.full((1, 1500, D_MODEL), fill, dtype=np.float16)
    assert probe_child.execute(FakeCT2(child.log, output=output), np, Path("."), "float16") == (
        (True, None) if ok else (False, "GPU_OUTPUT_INVALID"))


def test_encoder_output_ok_accepts_only_one_finite_nonzero_window():
    assert probe_child.encoder_output_ok((1, 1500, 768), True, True)
    assert probe_child.encoder_output_ok((1, 1500, 1280), True, True)    # turbo's width is fine too
    for shape, finite, nonzero in [((1, 1500, 768), False, True), ((1, 1500, 768), True, False),
                                   ((1, 750, 768), True, True), ((1, 1500), True, True), ((), True, True)]:
        assert not probe_child.encoder_output_ok(shape, finite, nonzero)


# -- importing the runtime ------------------------------------------------------------------------------------------


def test_import_runtime_refuses_a_missing_or_unpinned_ctranslate2_before_importing_it(monkeypatch):
    def missing(name):
        raise probe_child.metadata.PackageNotFoundError(name)

    imported_before = "ctranslate2" in sys.modules
    monkeypatch.setattr(probe_child.metadata, "version", missing)
    with pytest.raises(probe_child.RuntimeImportFailed) as err:
        probe_child.import_runtime()
    assert err.value.code == "CT2_NOT_INSTALLED"
    monkeypatch.setattr(probe_child.metadata, "version", lambda name: "4.9.0")
    with pytest.raises(probe_child.RuntimeImportFailed) as err:
        probe_child.import_runtime()
    assert err.value.code == "CT2_VERSION_MISMATCH"
    assert ("ctranslate2" in sys.modules) == imported_before            # an unpinned build is never even imported


def test_import_runtime_refuses_a_ctranslate2_without_its_compiled_extension(monkeypatch):
    monkeypatch.setattr(probe_child.metadata, "version", lambda name: gpu_runtime.CTRANSLATE2_VERSION)
    monkeypatch.setitem(sys.modules, "ctranslate2", SimpleNamespace(__version__="4.8.3"))      # the bare package
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace())
    with pytest.raises(probe_child.RuntimeImportFailed) as err:
        probe_child.import_runtime()
    assert err.value.code == "CT2_IMPORT_FAILED"


# -- the busy GPU: skip the cycle, store nothing ---------------------------------------------------------------------


def test_a_busy_gpu_lock_skips_the_attempt_before_any_step(child, monkeypatch):
    @contextmanager
    def busy(*a, **k):
        child.log.append("lock")
        yield False

    monkeypatch.setattr(probe_child, "gpu_slot", busy)
    doc = run(child)
    assert doc == {"ok": False, "error_code": "PROBE_SKIPPED_GPU_BUSY", "ctranslate2_version": None,
                   "driver_version": None}
    assert child.log == ["lock"]                                          # no model, device, runtime or CUDA work
    assert gpu_probe.normalize((json.dumps(doc) + "\n").encode(), 0, utcnow()).skipped


@pytest.fixture
def holder(fast):
    """Another process holds the GPU lock (as a GPU job would)."""
    proc = subprocess.Popen([worker_python(), "-c", HOLDER], stdout=subprocess.PIPE, env=worker_env(fast))
    assert proc.stdout.readline().strip() == b"LOCKED"
    yield proc
    proc.kill()
    proc.wait()


def _row(engine):
    with engine.connect() as conn:
        return conn.execute(select(SystemState.__table__).where(SystemState.key == "asr.gpu_probe")).mappings().first()


def store_at(engine, at, *, code=None, ok=False):
    gpu_probe.store_probe(engine, gpu_probe._record(at, ok=ok, error_code=code))


def test_the_production_child_skips_while_a_job_holds_the_gpu_and_the_scheduler_stores_nothing(fast, fast_engine,
                                                                                                holder):
    base = utcnow() - timedelta(seconds=30)
    store_at(fast_engine, base, code="CUDA_UNAVAILABLE")
    before = dict(_row(fast_engine))
    direct = gpu_probe.run_probe(gpu_probe.child_command(), timeout_s=120.0, env=worker_env(fast),
                                 cwd=fast.project_root)
    assert direct.skipped and (direct.ok, direct.error_code) == (False, "PROBE_SKIPPED_GPU_BUSY")
    scheduler = gpu_probe.GpuProbeScheduler(fast, fast_engine, env=lambda: worker_env(fast))
    assert scheduler.maybe_start() is True
    scheduler.join(120)
    assert not scheduler.running
    assert dict(_row(fast_engine)) == before                             # not even updated_at moved
    lock = lock_row(fast_engine)
    assert lock["pid"] == holder.pid and lock["state"] == "LOCKED"       # the job's lock was never touched


def _scheduler(settings, engine, mode, clock):
    return gpu_probe.GpuProbeScheduler(settings, engine, command=lambda: [sys.executable, str(DIAG), mode],
                                       env=lambda: dict(os.environ), clock=lambda: clock["now"])


def _cycle(settings, engine, mode, clock):
    scheduler = _scheduler(settings, engine, mode, clock)
    assert scheduler.maybe_start() is True
    scheduler.join(60)


def test_a_skipped_cycle_neither_resets_nor_extends_a_definitive_outage(env):
    from factory.backend.pipeline import maintenance
    from test_asr_runtime import old_gpu_job

    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow() - timedelta(seconds=650)
    store_at(engine, base, code="CUBLAS_MISSING")
    store_at(engine, base + timedelta(seconds=300), code="CUBLAS_MISSING")
    before = dict(_row(engine))
    clock = {"now": base + timedelta(seconds=600)}
    _cycle(settings, engine, "skipped", clock)                           # the GPU was busy: no result
    assert dict(_row(engine)) == before                                  # unusable_since and checked_at unchanged
    record = stored(engine)
    assert record["unusable_since"] == base.isoformat()
    assert record["checked_at"] == (base + timedelta(seconds=300)).isoformat()
    ttl = gpu_probe.probe_ttl_s(settings)
    stale = base + timedelta(seconds=300 + ttl + 1)                      # only skips since: the record went stale
    assert gpu_probe.definitive_outage(record, stale, ttl) is None
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=stale) == []      # a skip never extends it
    store_at(engine, base + timedelta(seconds=600), code="CUBLAS_MISSING")               # the next real answer ...
    assert stored(engine)["unusable_since"] == base.isoformat()                          # ... continues it


def test_a_skipped_cycle_does_not_refresh_a_usable_record(env):
    settings, engine, _account = env
    base = utcnow() - timedelta(seconds=10)
    store_at(engine, base, ok=True)
    before = dict(_row(engine))
    _cycle(settings, engine, "skipped", {"now": utcnow()})
    assert dict(_row(engine)) == before
    record = parse_probe(stored(engine))
    ttl = gpu_probe.probe_ttl_s(settings)
    assert probe_usable(record, base + timedelta(seconds=ttl - 1), ttl)
    assert not probe_usable(record, base + timedelta(seconds=ttl + 1), ttl)   # freshness is not extended by a skip


def test_store_probe_itself_refuses_a_skipped_result(env):
    settings, engine, _account = env
    store_at(engine, utcnow(), code="CUDA_UNAVAILABLE")
    before = dict(_row(engine))
    skipped = gpu_probe._record(utcnow(), ok=False, error_code=gpu_probe.SKIPPED_GPU_BUSY)
    assert skipped.skipped and gpu_probe.store_probe(engine, skipped) is False
    assert dict(_row(engine)) == before


def test_a_skip_line_from_a_child_that_then_crashed_is_a_crash_and_is_stored_as_unknown(env):
    settings, engine, _account = env
    _cycle(settings, engine, "skipped_but_crashed", {"now": utcnow()})
    record = stored(engine)
    assert (record["error_code"], record["health"]) == (gpu_probe.CRASHED, "UNKNOWN")


# -- inside the GPU mutex every resource read is explicitly bounded (Astra A warning, adjudicated) ------------------


def test_the_probe_never_waits_for_the_lock_and_reads_free_vram_once_with_an_explicit_short_bound(child, monkeypatch):
    acquires = []

    class SpyLock(GpuLock):
        def acquire(self, owner, *, timeout_s, wait=True):
            acquires.append((timeout_s, wait))
            return super().acquire(owner, timeout_s=timeout_s, wait=wait)

    monkeypatch.setattr(probe_child, "GpuLock", SpyLock)
    assert run(child)["ok"] is True
    assert acquires == [(0.0, False)]                       # no wait for the mutex, none for a recovering lock
    assert child.vram_reads == [{"timeout_s": probe_child.VRAM_QUERY_TIMEOUT_S}]      # one read, bounded
    assert child.device_timeouts == [probe_child.DEVICE_TIMEOUT_S]
    default = inspect.signature(core_gpu.query_gpu).parameters["timeout_s"].default
    assert probe_child.VRAM_QUERY_TIMEOUT_S < default       # the 20 s nvidia-smi default never applies in the mutex
    assert probe_child.VRAM_QUERY_TIMEOUT_S + probe_child.DEVICE_TIMEOUT_S < Settings().gpu_probe_timeout_s


def test_query_device_hands_its_bound_to_nvidia_smi_and_a_timeout_is_no_answer(monkeypatch):
    bounds = []

    def slow(command, **kwargs):
        bounds.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(core_gpu, "find_nvidia_smi", lambda: "nvidia-smi")
    monkeypatch.setattr(core_gpu.subprocess, "run", slow)
    assert core_gpu.query_gpu(timeout_s=probe_child.VRAM_QUERY_TIMEOUT_S) is None
    assert core_gpu.query_device(0, timeout_s=probe_child.DEVICE_TIMEOUT_S) == DeviceQuery(None)   # not "absent"
    assert bounds == [probe_child.VRAM_QUERY_TIMEOUT_S, probe_child.DEVICE_TIMEOUT_S]


def _next_owner_gets_the_lock(settings, engine) -> bool:
    me = current_identity()
    lock = GpuLock(settings, engine, vram_query=lambda: None)
    try:
        return lock.acquire(GpuOwner("w-next", me.pid, me.create_time, None, "diag", 0), timeout_s=1.0).acquired
    finally:
        lock.close()


def test_a_vram_read_that_timed_out_is_unknown_never_definitive_and_the_lock_is_released(child, fast_engine):
    child.vram = None                                       # what query_gpu returns when nvidia-smi does not answer
    child.device = DeviceQuery(None)                        # and the device query cannot tell either
    doc = run(child)
    assert (doc["ok"], doc["error_code"], health(doc)) == (False, "DEVICE_QUERY_FAILED", "UNKNOWN")
    assert steps(child.log) == ["validate", "device"]       # no runtime work after an unclear device answer
    assert lock_row(fast_engine)["state"] == "RECOVERING"   # released, not left LOCKED
    assert _next_owner_gets_the_lock(child.settings, fast_engine)


def test_a_vram_read_that_fails_releases_the_mutex_and_is_unknown_never_definitive(child, fast_engine, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("nvidia-smi broke")

    out = io.StringIO()
    monkeypatch.setattr(probe_child, "query_gpu", broken)
    monkeypatch.setattr(probe_child, "get_settings", lambda: child.settings)
    monkeypatch.setattr(probe_child, "configure_logging", lambda *a, **k: None)
    monkeypatch.setattr(sys, "stdout", out)
    assert probe_child.main() == 0
    assert json.loads(out.getvalue())["error_code"] == "PROBE_INTERNAL_ERROR"
    assert gpu_probe.normalize(out.getvalue().encode(), 0, utcnow()).health == "UNKNOWN"
    assert child.log == []                                  # nothing was tested
    assert lock_row(fast_engine)["state"] != "LOCKED"       # the probe never became the owner
    assert _next_owner_gets_the_lock(child.settings, fast_engine)


def test_short_free_vram_is_still_a_skip_after_one_bounded_read(child, fast_engine):
    child.vram = GpuInfo("RTX 3060 Laptop", "616.92", 6144, 5800, 344)     # far below 1024 + the 512 MiB margin
    doc = run(child)
    assert (doc["error_code"], child.log) == ("PROBE_SKIPPED_GPU_BUSY", [])
    assert child.vram_reads == [{"timeout_s": probe_child.VRAM_QUERY_TIMEOUT_S}]
    assert gpu_probe.normalize((json.dumps(doc) + "\n").encode(), 0, utcnow()).skipped
    assert lock_row(fast_engine)["state"] == "AVAILABLE"    # refused before it was ever LOCKED


# -- the child's entry point -------------------------------------------------------------------------------------


def test_main_always_prints_exactly_one_protocol_line_even_when_the_probe_raises(monkeypatch, fast):
    def boom(settings):
        raise RuntimeError("unexpected")

    out = io.StringIO()
    monkeypatch.setattr(probe_child, "probe", boom)
    monkeypatch.setattr(probe_child, "get_settings", lambda: fast)
    monkeypatch.setattr(probe_child, "configure_logging", lambda *a, **k: None)
    monkeypatch.setattr(sys, "stdout", out)
    assert probe_child.main() == 0
    lines = out.getvalue().splitlines()
    assert len(lines) == 1 and json.loads(lines[0]) == {"ok": False, "error_code": "PROBE_INTERNAL_ERROR",
                                                        "ctranslate2_version": None, "driver_version": None}
    assert gpu_probe.normalize(out.getvalue().encode(), 0, utcnow()).health == "UNKNOWN"


def test_versions_the_parent_would_refuse_are_dropped_by_the_child_not_sent():
    doc = probe_child.result(True, None, ctranslate2_version="4.8.3 bad", driver_version="x" * 80)
    assert doc["ctranslate2_version"] is None and doc["driver_version"] is None
    assert gpu_probe.normalize(json.dumps(doc).encode(), 0, utcnow()).ok is True
