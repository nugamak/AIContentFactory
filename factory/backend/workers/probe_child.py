"""The GPU probe child process (S1 plan §5.5 / G11, DECISIONS S1.2c-PROBE).

``python -m factory.backend.workers.probe_child``.

It makes ONE bounded attempt and prints ONE JSON line (see ``gpu_probe``):

1. the GPU lock is taken WITHOUT waiting; when the GPU is busy (a job holds it, it is still recovering from one,
   free VRAM is short) nothing is tested and the line says ``PROBE_SKIPPED_GPU_BUSY`` (the parent stores nothing);
2. the pinned local model of the probe profile (``[defaults] probe``: small, float16) must validate, sizes and
   sha256, from local files only (``MODEL_NOT_PINNED`` / ``MODEL_NOT_PREPARED`` / ``MODEL_INVALID``);
3. nvidia-smi: no NVIDIA driver tool, or "No devices were found" -> ``CUDA_UNAVAILABLE``; no clear answer ->
   ``DEVICE_QUERY_FAILED``;
4. the pinned cuBLAS is preloaded by absolute path (``asr.gpu_runtime``); not installed -> ``CUBLAS_MISSING``;
5. only then is ctranslate2 imported (the pinned version only), and it must see a CUDA device;
6. the probe model is loaded on CUDA and encodes one 30 s window of silence features; the output must be a finite
   (1, 1500, d) array that is not all zeros, else ``GPU_OUTPUT_INVALID``.

After ANY failed GPU call the child reports and exits: it never retries and makes no further CUDA call (after some
GPU failures a second call in the same process can hang, S1.2c preflight). Native objects stay referenced and the
process ends with ``os._exit``, so nothing is torn down on the GPU after a failure. Nothing here touches the
network. The parent owns the timeout, crash and bad-output handling. ctranslate2 and numpy are imported only in
step 5, so importing this module (the supervisor does) loads no ASR runtime.
"""

from __future__ import annotations

import functools
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import metadata
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from factory.backend.asr import gpu_runtime
from factory.backend.asr.backend import AsrError
from factory.backend.asr.config import AsrConfig, Profile, asr_config
from factory.backend.asr.models import validate_local_model
from factory.backend.core.gpu import query_device, query_gpu
from factory.backend.core.ids import new_ulid
from factory.backend.core.logging import configure_logging, get_logger
from factory.backend.core.process import current_identity
from factory.backend.database.base import make_engine
from factory.backend.settings import Settings, get_settings
from factory.backend.workers.gpu_lock import GpuLock, GpuOwner
from factory.backend.workers.gpu_probe import CUDA_UNAVAILABLE, SKIPPED_GPU_BUSY, VERSION_RE

log = get_logger(__name__)

PROBE_STAGE = "gpu_probe"                    # the stage the GPU lock registry shows while the probe holds it
# Each nvidia-smi call made while the child holds the GPU mutex has an explicit bound, and together they stay far
# inside the parent's probe timeout (Settings.gpu_probe_timeout_s, 60 s by default). nvidia-smi answers in ~0.2 s.
VRAM_QUERY_TIMEOUT_S = 5.0                   # the lock's single free-VRAM read (query_gpu would allow 20 s)
DEVICE_TIMEOUT_S = 10.0
ENCODER_FRAMES = 3000                        # one 30 s window of features; the encoder halves it to 1500 states
DEVICE_QUERY_FAILED = "DEVICE_QUERY_FAILED"
CT2_NOT_INSTALLED = "CT2_NOT_INSTALLED"
CT2_VERSION_MISMATCH = "CT2_VERSION_MISMATCH"
CT2_IMPORT_FAILED = "CT2_IMPORT_FAILED"
CUDA_DEVICE_NOT_VISIBLE = "CUDA_DEVICE_NOT_VISIBLE"     # nvidia-smi sees the GPU, the CUDA runtime does not
GPU_MODEL_LOAD_FAILED = "GPU_MODEL_LOAD_FAILED"
GPU_EXECUTION_FAILED = "GPU_EXECUTION_FAILED"
GPU_OUTPUT_INVALID = "GPU_OUTPUT_INVALID"
PROBE_INTERNAL_ERROR = "PROBE_INTERNAL_ERROR"

_RETAINED: list[Any] = []                    # native GPU objects stay alive until the process exits


class RuntimeImportFailed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def result(ok: bool, code: str | None, *, ctranslate2_version: str | None = None,
           driver_version: str | None = None) -> dict[str, Any]:
    """The one line of the protocol. Version texts the parent would refuse are left out instead."""
    def text(value: str | None) -> str | None:
        return value if isinstance(value, str) and VERSION_RE.fullmatch(value) else None

    return {"ok": ok, "error_code": code, "ctranslate2_version": text(ctranslate2_version),
            "driver_version": text(driver_version)}


@contextmanager
def gpu_slot(settings: Settings, engine: Engine, est_vram_mb: int) -> Iterator[bool]:
    """The GPU lock for this one attempt, taken WITHOUT waiting (DECISIONS S1.2c-PROBE-LOCK). False: the GPU is held
    by a job, is still recovering from one, or is short of free VRAM; the attempt is skipped. The lock reads free
    VRAM once, inside the mutex, bounded by VRAM_QUERY_TIMEOUT_S (no answer means no VRAM veto, as for any owner)."""
    lock = GpuLock(settings, engine, vram_query=functools.partial(query_gpu, timeout_s=VRAM_QUERY_TIMEOUT_S))
    me = current_identity()
    try:
        outcome = lock.acquire(GpuOwner(new_ulid(), me.pid, me.create_time, None, PROBE_STAGE, est_vram_mb),
                               timeout_s=0.0, wait=False)
        if not outcome.acquired:
            log.info("gpu_probe.child_skipped", reason=outcome.reason)
            yield False
            return
        try:
            yield True
        finally:
            lock.release()
    finally:
        lock.close()


def import_runtime() -> tuple[Any, Any]:
    """ctranslate2 (the pinned version only) and numpy. Called only after cuBLAS is preloaded."""
    try:
        installed = metadata.version(gpu_runtime.CTRANSLATE2_DIST)
    except metadata.PackageNotFoundError:
        raise RuntimeImportFailed(CT2_NOT_INSTALLED) from None
    if installed != gpu_runtime.CTRANSLATE2_VERSION:
        raise RuntimeImportFailed(CT2_VERSION_MISMATCH)
    try:
        import ctranslate2
        import numpy
    except (ImportError, OSError):
        raise RuntimeImportFailed(CT2_IMPORT_FAILED) from None
    if not all(hasattr(ctranslate2, name) for name in ("get_cuda_device_count", "models", "StorageView")):
        raise RuntimeImportFailed(CT2_IMPORT_FAILED)          # the package imported without its compiled extension
    return ctranslate2, numpy


def encoder_output_ok(shape: tuple[int, ...], finite: bool, nonzero: bool) -> bool:
    """One (1, 1500, d) window of encoder states, all finite and not all zeros."""
    return (len(shape) == 3 and shape[0] == 1 and shape[1] == ENCODER_FRAMES // 2 and shape[2] > 0
            and finite and nonzero)


def execute(ct2: Any, np: Any, directory: Path, compute_type: str) -> tuple[bool, str | None]:
    """ONE model load and ONE encode on CUDA. Any failure ends the attempt: no retry and no further CUDA call."""
    try:
        if ct2.get_cuda_device_count() < 1:
            return False, CUDA_DEVICE_NOT_VISIBLE
    except Exception:  # noqa: BLE001 - the first CUDA call failed: report it, call nothing else
        return False, GPU_EXECUTION_FAILED
    try:
        model = ct2.models.Whisper(str(directory), device="cuda", device_index=0, compute_type=compute_type)
    except Exception:  # noqa: BLE001 - see above
        return False, GPU_MODEL_LOAD_FAILED
    _RETAINED.append(model)
    try:
        features = np.zeros((1, model.n_mels, ENCODER_FRAMES), dtype=np.float32)
        output = model.encode(ct2.StorageView.from_array(features), to_cpu=True)
        _RETAINED.append(output)
        values = np.asarray(output, dtype=np.float32)
        shape = tuple(int(n) for n in values.shape)
        finite, nonzero = bool(np.isfinite(values).all()), bool(np.any(values))
    except Exception:  # noqa: BLE001 - see above
        return False, GPU_EXECUTION_FAILED
    if not encoder_output_ok(shape, finite, nonzero):
        return False, GPU_OUTPUT_INVALID
    return True, None


def checks(settings: Settings, config: AsrConfig, profile: Profile) -> dict[str, Any]:
    """Steps 2-6 of the module docstring, in that order, under the GPU lock."""
    try:
        model = validate_local_model(profile.model, config.models[profile.model], settings.asr_models_dir)
    except AsrError as exc:
        return result(False, exc.code)
    device = query_device(0, timeout_s=DEVICE_TIMEOUT_S)
    if device.present is False:
        return result(False, CUDA_UNAVAILABLE)
    if device.present is not True or device.info is None:
        return result(False, DEVICE_QUERY_FAILED)
    driver = device.info.driver
    try:
        gpu_runtime.prepare_cublas()
    except gpu_runtime.GpuRuntimeError as exc:
        return result(False, exc.code, driver_version=driver)
    try:
        ct2, np = import_runtime()
    except RuntimeImportFailed as exc:
        return result(False, exc.code, driver_version=driver)
    ok, code = execute(ct2, np, model.directory, profile.compute_type)
    return result(ok, code, ctranslate2_version=getattr(ct2, "__version__", None), driver_version=driver)


def probe(settings: Settings) -> dict[str, Any]:
    config = asr_config(settings.configs_dir)
    profile = config.profile(config.defaults.probe)
    engine = make_engine(settings.db_url)
    try:
        with gpu_slot(settings, engine, profile.est_vram_mb or 0) as held:
            if not held:
                return result(False, SKIPPED_GPU_BUSY)
            return checks(settings, config, profile)
    finally:
        engine.dispose()


def main() -> int:
    try:
        settings = get_settings()
        configure_logging(settings.logs_dir, settings.log_level, filename="gpu-probe.jsonl")
        doc = probe(settings)
    except Exception as exc:  # noqa: BLE001 - one bounded attempt: report, never raise
        log.warning("gpu_probe.child_failed", error=type(exc).__name__)
        doc = result(False, PROBE_INTERNAL_ERROR)
    if not doc["ok"]:
        log.info("gpu_probe.child_result", error_code=doc["error_code"])
    sys.stdout.write(json.dumps(doc) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    status = main()
    os._exit(status)                          # no interpreter teardown: nothing is destroyed on the GPU after a failure
