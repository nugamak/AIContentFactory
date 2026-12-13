"""The GPU capability probe, run OUTSIDE any worker (S1 plan §5.5 / G11). Supervisor side; no ASR import.

Routing (``asr.device.pin_at_finalize``) needs a fresh probe record, and the supervisor spawns a GPU worker
only for a GPU job, so the probe cannot depend on a GPU worker (G11). The supervisor therefore starts a
separate short-lived process that tests the GPU runtime and prints ONE small JSON line::

    {"ok": bool, "error_code": "UPPER_SNAKE" | null, "ctranslate2_version": str | null, "driver_version": str | null}

The parent never trusts the child beyond that line:

* the output is read up to ``MAX_OUTPUT`` bytes; the line is validated and normalised, and ``checked_at`` is
  stamped by the parent in UTC (never taken from the child);
* ``ok`` counts only when the child also exited with code 0;
* a timeout kills the whole process tree (Job Object / process group), a crash or silence is reported as such;
* the record goes to ``system_state["asr.gpu_probe"]`` in one short transaction, never while the child runs.

Outcomes: ``ok`` | ``PROBE_TIMEOUT`` | ``PROBE_CRASHED`` | ``PROBE_BAD_OUTPUT`` | an error code the child
reported. The child (``probe_child``, S1.2c) makes ONE bounded attempt: the pinned local probe model, the device,
the pinned cuBLAS runtime, then one real CTranslate2 load + ``encode()`` on CUDA whose output must be finite.
It no longer reports ``PROBE_NOT_CONFIGURED`` (the S1.2b placeholder); that code stays definitive for old records.

The probe never contends with a GPU job (DECISIONS S1.2c-PROBE-LOCK): the child takes the GPU lock without
waiting, and when the GPU is busy (a job holds it, it is still recovering, free VRAM is short) it reports
``PROBE_SKIPPED_GPU_BUSY``. A skipped cycle is not a result: nothing is stored, so the previous record, its
``unusable_since`` and the outage continuity stay exactly as they were, and the TTL makes an old record stale.

Health and the unavailability window (what ``pipeline.maintenance.close_unleasable_gpu_jobs`` may act on)::

    USABLE                  the probe succeeded                          unusable_since = null
    DEFINITIVE_UNAVAILABLE  an explicit "no" from the allowlist ``DEFINITIVE_CODES`` (PROBE_NOT_CONFIGURED,
                            GPU_DISABLED_BY_CONFIG, CUDA_UNAVAILABLE, CUBLAS_MISSING); no other code is ever
                            definitive                                   unusable_since = start of the CONTINUOUS run
    UNKNOWN                 timeout / crash / bad output / pending / any other code / missing / stale   unusable_since = null

The first definitive result starts the window at its ``checked_at``; a later definitive result that follows within
the probe TTL keeps it; USABLE or UNKNOWN clears it. Ambiguous evidence therefore never terminalizes a job.
The supervisor resets the record to UNKNOWN (``PROBE_PENDING``) at start, so a record left by a previous process
can never terminalize anything before a probe of the current process has completed.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine

from factory.backend.asr.config import asr_config
from factory.backend.asr.device import PROBE_STATE_KEY, parse_probe
from factory.backend.asr.gpu_runtime import CUBLAS_MISSING
from factory.backend.asr.types import as_utc
from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.core.process import identify, kill_tree
from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import read_state, write_state
from factory.backend.settings import Settings
from factory.backend.workers.jobobject import create_container

log = get_logger(__name__)

MAX_OUTPUT = 4096
NOT_CONFIGURED = "PROBE_NOT_CONFIGURED"        # the S1.2b placeholder child; the real probe never reports it
TIMEOUT = "PROBE_TIMEOUT"
CRASHED = "PROBE_CRASHED"
BAD_OUTPUT = "PROBE_BAD_OUTPUT"
PENDING = "PROBE_PENDING"                      # written at supervisor start: no probe of this process has finished yet
SKIPPED_GPU_BUSY = "PROBE_SKIPPED_GPU_BUSY"    # the child found the GPU busy and tested nothing: never stored
DISABLED_BY_CONFIG = "GPU_DISABLED_BY_CONFIG"  # settings.gpu_enabled is false: an explicit, definitive "no"
USABLE = "USABLE"
DEFINITIVE_UNAVAILABLE = "DEFINITIVE_UNAVAILABLE"
UNKNOWN = "UNKNOWN"
CUDA_UNAVAILABLE = "CUDA_UNAVAILABLE"          # nvidia-smi: no NVIDIA driver tool, or "No devices were found"
# The ONLY codes that mean "the GPU is definitively unavailable". This is a safety contract of the protocol, not an
# operator setting (a configuration change must not be able to turn an arbitrary probe failure into an irreversible
# GPU_DISABLED). A code is added here only when the real probe actually emits it with tested semantics:
# CUBLAS_MISSING (S1.2c) means the pinned cuBLAS package or one of its DLLs is genuinely not installed; a cuBLAS
# that is there but fails to load or mismatches stays UNKNOWN.
DEFINITIVE_CODES = frozenset({NOT_CONFIGURED, DISABLED_BY_CONFIG, CUDA_UNAVAILABLE, CUBLAS_MISSING})
DEFAULT_TTL_S = 900.0
_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,39}$")
VERSION_RE = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")
CHILD_MODULE = "factory.backend.workers.probe_child"


@dataclass(frozen=True)
class ProbeResult:
    record: dict[str, object]            # the normalised ``system_state`` value (``unusable_since`` is added on store)
    ok: bool
    error_code: str | None
    health: str = UNKNOWN

    @property
    def skipped(self) -> bool:
        """The child found the GPU busy and tested nothing: this cycle has no result and is never stored."""
        return not self.ok and self.error_code == SKIPPED_GPU_BUSY


def classify(ok: bool, error_code: str | None) -> str:
    """The health of one probe result. Conservative: only an allowlisted code is definitive; every other failure
    (timeout, crash, bad output, pending, no code, any code that merely has the right shape) is UNKNOWN."""
    if ok:
        return USABLE
    if error_code in DEFINITIVE_CODES:
        return DEFINITIVE_UNAVAILABLE
    return UNKNOWN


def _record(now: datetime, *, ok: bool, error_code: str | None, ctranslate2_version: str | None = None,
            driver_version: str | None = None) -> ProbeResult:
    health = classify(ok, error_code)
    record = {"ok": ok, "error_code": error_code, "checked_at": now.isoformat(),
              "ctranslate2_version": ctranslate2_version, "driver_version": driver_version,
              "health": health, "unusable_since": None}
    if parse_probe(record) is None:                       # the record must be readable by the device pinning
        raise ValueError("internal error: the normalised probe record is unreadable")
    return ProbeResult(record, ok, error_code, health)


def normalize(output: bytes, returncode: int | None, now: datetime) -> ProbeResult:
    """The child's stdout + exit code -> a normalised record. Distrusts everything."""
    if returncode is None or returncode != 0:
        return _record(now, ok=False, error_code=CRASHED)
    try:
        if len(output) > MAX_OUTPUT:
            raise ValueError("too large")
        doc = json.loads(output.decode("utf-8").strip().splitlines()[-1])
    except (ValueError, IndexError, RecursionError):      # RecursionError: bounded but deeply nested JSON
        return _record(now, ok=False, error_code=BAD_OUTPUT)
    if not isinstance(doc, dict) or not isinstance(doc.get("ok"), bool):
        return _record(now, ok=False, error_code=BAD_OUTPUT)
    versions = {}
    for name in ("ctranslate2_version", "driver_version"):
        value = doc.get(name)
        if value is not None and not (isinstance(value, str) and VERSION_RE.fullmatch(value)):
            return _record(now, ok=False, error_code=BAD_OUTPUT)
        versions[name] = value
    code = doc.get("error_code")
    if doc["ok"]:
        if code is not None:
            return _record(now, ok=False, error_code=BAD_OUTPUT)
        return _record(now, ok=True, error_code=None, **versions)
    if not (isinstance(code, str) and _CODE_RE.fullmatch(code)):
        return _record(now, ok=False, error_code=BAD_OUTPUT)
    return _record(now, ok=False, error_code=code, **versions)


def _kill_unattached_child(proc: subprocess.Popen, identity, container) -> None:
    """The child exists but could not be put into its container: kill it (and anything it already started)."""
    try:
        container.terminate_all()
    except Exception:  # noqa: BLE001 - the container is the thing that just failed
        pass
    if identity is not None:
        kill_tree(identity.pid, identity.create_time)      # children are collected first, then the root dies
    if proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        log.error("gpu_probe.child_survived_kill", pid=proc.pid)


def run_probe(command: Sequence[str], *, timeout_s: float, env: Mapping[str, str] | None = None,
              cwd: Path | None = None, clock: Callable[[], datetime] = utcnow) -> ProbeResult:
    """Run ``command`` as the probe child with a hard timeout; always returns a record, never raises for the child."""
    container = create_container()
    try:
        proc = subprocess.Popen(list(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, cwd=cwd, env=dict(env) if env is not None else None,
                                **container.popen_kwargs())
    except OSError as exc:
        container.close()
        log.warning("gpu_probe.spawn_failed", error=type(exc).__name__)
        return _record(clock(), ok=False, error_code=CRASHED)
    identity = identify(proc.pid)                         # captured at once: kill_tree re-checks it, so a reused PID is safe
    try:
        container.add(proc)
    except Exception as exc:  # noqa: BLE001 - whatever stopped the attachment, the child must not be left running
        log.warning("gpu_probe.container_add_failed", error=type(exc).__name__)
        _kill_unattached_child(proc, identity, container)
        try:
            container.close()
        except Exception as close_exc:  # noqa: BLE001 - the child is already dead; the result must still be returned
            log.warning("gpu_probe.container_close_failed", error=type(close_exc).__name__)
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
        return _record(clock(), ok=False, error_code=CRASHED)
    chunks: list[bytes] = []
    wake = threading.Event()                              # set when the child exited OR wrote more than it may
    try:
        assert proc.stdout is not None

        def read() -> None:
            chunks.append(proc.stdout.read(MAX_OUTPUT + 1))
            if len(chunks[0]) > MAX_OUTPUT:
                wake.set()

        def wait_exit() -> None:
            proc.wait()
            wake.set()

        reader = threading.Thread(target=read, name="gpu-probe-reader", daemon=True)
        waiter = threading.Thread(target=wait_exit, name="gpu-probe-waiter", daemon=True)
        reader.start()
        waiter.start()
        if not wake.wait(timeout_s):
            container.terminate_all()                    # the whole tree, not only the child
            proc.kill()
            proc.wait()
            reader.join(timeout=5)
            return _record(clock(), ok=False, error_code=TIMEOUT)
        if proc.poll() is None:                          # woken by the output limit: a flood, not a result
            container.terminate_all()
            proc.kill()
            proc.wait()
            return _record(clock(), ok=False, error_code=BAD_OUTPUT)
        reader.join(timeout=5)
        return normalize(b"".join(chunks), proc.returncode, clock())
    finally:
        container.close()                                # kill-on-close: nothing outlives the probe
        if proc.stdout is not None:
            proc.stdout.close()


@dataclass(frozen=True)
class ProbeHealth:
    health: str
    checked_at: datetime
    unusable_since: datetime | None
    error_code: str | None


def parse_health(value: object) -> ProbeHealth | None:
    """The stored record -> its health, or None when it is missing or malformed. Conservative: a record without
    a valid health (an older record) is never DEFINITIVE; ``ok`` always wins; a definitive record needs a valid
    ``unusable_since`` that is not after its own ``checked_at``."""
    probe = parse_probe(value)
    if probe is None or not isinstance(value, dict):
        return None
    health = value.get("health")
    if probe.ok:
        health = USABLE
    elif health not in (DEFINITIVE_UNAVAILABLE, UNKNOWN):
        health = UNKNOWN
    since = None
    raw = value.get("unusable_since")
    if raw is not None:
        try:
            since = as_utc(datetime.fromisoformat(str(raw)))
        except ValueError:
            since = None
    if health == DEFINITIVE_UNAVAILABLE and (since is None or since > probe.checked_at):
        health = UNKNOWN
    return ProbeHealth(health, probe.checked_at, since if health == DEFINITIVE_UNAVAILABLE else None, probe.error_code)


def definitive_outage(record: object, now: datetime, ttl_s: float) -> timedelta | None:
    """How long the GPU has been CONTINUOUSLY and DEFINITIVELY unavailable, or None when the current evidence is not
    a fresh definitive "unavailable" (usable, unknown, stale, missing, malformed)."""
    parsed = parse_health(record)
    if parsed is None or parsed.health != DEFINITIVE_UNAVAILABLE or parsed.unusable_since is None:
        return None
    now = as_utc(now)
    if not timedelta(0) <= now - parsed.checked_at <= timedelta(seconds=ttl_s):
        return None
    return now - parsed.unusable_since


def with_window(previous: object, record: dict[str, object], ttl_s: float) -> dict[str, object]:
    """``record`` with its ``unusable_since`` set from the state machine above and the previous stored record."""
    since = None
    if record["health"] == DEFINITIVE_UNAVAILABLE:
        since = str(record["checked_at"])
        before = parse_health(previous)
        if before is not None and before.health == DEFINITIVE_UNAVAILABLE and before.unusable_since is not None:
            gap = as_utc(datetime.fromisoformat(str(record["checked_at"]))) - before.checked_at
            if timedelta(0) <= gap <= timedelta(seconds=ttl_s):
                since = before.unusable_since.isoformat()
    return {**record, "unusable_since": since}


def probe_ttl_s(settings: Settings) -> float:
    return asr_config(settings.configs_dir).limits.gpu_probe_ttl_s


def store_probe(engine: Engine, result: ProbeResult, *, ttl_s: float = DEFAULT_TTL_S) -> bool:
    """Merge the result into ``system_state`` (one short transaction: the previous record and the new one are
    read and written atomically, so the unavailability window is never torn). A skipped cycle writes nothing and
    returns False: the stored record, its ``unusable_since`` and the outage continuity stay as they were."""
    if result.skipped:
        return False
    with write_transaction(engine) as conn:
        previous = read_state(conn, PROBE_STATE_KEY)
        write_state(conn, PROBE_STATE_KEY, with_window(previous, dict(result.record), ttl_s), actor="gpu_probe")
    return True


def reset_probe(engine: Engine, *, ttl_s: float = DEFAULT_TTL_S, clock: Callable[[], datetime] = utcnow) -> None:
    """Supervisor start: forget what a previous process knew. UNKNOWN clears the window."""
    store_probe(engine, _record(clock(), ok=False, error_code=PENDING), ttl_s=ttl_s)


def disabled_result(now: datetime) -> ProbeResult:
    """The GPU is switched off by configuration: a definitive, fresh "unavailable" without any child."""
    return _record(now, ok=False, error_code=DISABLED_BY_CONFIG)


def child_command() -> list[str]:
    from factory.backend.workers.supervisor import worker_python

    # The portable interpreter ignores PYTHONDONTWRITEBYTECODE. As with workers,
    # preserve the launcher's -B so the probe cannot change the verified installation.
    flags = ["-B"] if sys.dont_write_bytecode else []
    return [worker_python(), *flags, "-m", CHILD_MODULE]


class GpuProbeScheduler:
    """Starts the probe at supervisor start and then at most every ``gpu_probe_interval_s``, one at a time, in a
    background thread so the supervisor tick never waits for it. With the GPU disabled by configuration no child
    runs; the scheduler keeps the definitive "disabled" record fresh instead."""

    def __init__(self, settings: Settings, engine: Engine, *, command: Callable[[], Sequence[str]] = child_command,
                 env: Callable[[], Mapping[str, str]] | None = None,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.settings, self.engine, self._command, self._env, self._clock = settings, engine, command, env, clock
        self._thread: threading.Thread | None = None
        self._last_started: datetime | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def maybe_start(self) -> bool:
        if self.running:
            return False
        now = self._clock()
        if self._last_started is not None and (now - self._last_started).total_seconds() < self.settings.gpu_probe_interval_s:
            return False
        self._last_started = now
        self._thread = threading.Thread(target=self._run, name="gpu-probe", daemon=True)
        self._thread.start()
        return True

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        try:
            if self.settings.gpu_enabled:
                result = run_probe(self._command(), timeout_s=self.settings.gpu_probe_timeout_s,
                                   env=self._env() if self._env else None, cwd=self.settings.project_root,
                                   clock=self._clock)
            else:
                result = disabled_result(self._clock())
            if result.skipped:                    # the GPU is busy: no result this cycle, the record stays as is
                log.info("gpu_probe.skipped", error_code=result.error_code)
                return
            store_probe(self.engine, result, ttl_s=probe_ttl_s(self.settings))
            log.info("gpu_probe.done", health=result.health, error_code=result.error_code)
        except Exception as exc:  # noqa: BLE001 - a failed probe leaves the old record to go stale: UNKNOWN
            log.warning("gpu_probe.failed", error=type(exc).__name__)
