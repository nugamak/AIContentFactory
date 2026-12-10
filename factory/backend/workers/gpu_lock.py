"""GPU lock: OS mutex + PID-aware DB registry + heartbeat (spec §50–54, report sections S, T).

The OS object is the source of truth. When its owner dies, the OS releases it
(WAIT_ABANDONED on Windows, the flock goes away on POSIX), so the lock can
never stay stuck the way a ``gpu_locked=true`` flag does (spec §51).
The ``gpu_locks`` row only describes the owner for the dashboard (spec §53)
and for recovery.

Lifecycle (report section T):

    AVAILABLE -> LOCKED (heartbeat every 5 s) -> release -> RECOVERING -> AVAILABLE
    LOCKED with a dead owner or a heartbeat older than 30 s -> STALE
    STALE with a dead owner -> RECOVERING; with a live, hung owner the
    supervisor kills that worker.
    RECOVERING: cooldown, then free VRAM must be back above the need.

Windows mutexes belong to a thread: call acquire() and release() on the
same thread. The heartbeat thread only writes the DB row.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import Engine, insert, select, update

from factory.backend.core import comfy_wire
from factory.backend.core.gpu import GpuInfo, query_gpu
from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.core.process import is_alive
from factory.backend.database.base import write_transaction
from factory.backend.database.models import GpuLockRecord, Job
from factory.backend.settings import Settings

log = get_logger(__name__)
_locks = GpuLockRecord.__table__


class GpuLockState(StrEnum):
    AVAILABLE = "AVAILABLE"
    LOCKED = "LOCKED"
    STALE = "STALE"
    RECOVERING = "RECOVERING"


class MutexResult(StrEnum):
    ACQUIRED = "ACQUIRED"
    ABANDONED = "ABANDONED"   # the previous owner died while holding it
    TIMEOUT = "TIMEOUT"


# -- OS mutex implementations ------------------------------------------------

class _WindowsNamedMutex:
    _WAIT_OBJECT_0 = 0x0
    _WAIT_ABANDONED = 0x80
    _WAIT_TIMEOUT = 0x102

    def __init__(self, name: str, _settings: Settings) -> None:
        import win32event  # type: ignore[import-not-found]

        self._win32event = win32event
        # Local\ = per logon session; no admin rights needed (unlike Global\).
        self._handle = win32event.CreateMutex(None, False, f"Local\\{name}")

    def acquire(self, timeout_s: float) -> MutexResult:
        rc = self._win32event.WaitForSingleObject(self._handle, max(0, int(timeout_s * 1000)))
        if rc == self._WAIT_OBJECT_0:
            return MutexResult.ACQUIRED
        if rc == self._WAIT_ABANDONED:
            return MutexResult.ABANDONED
        if rc == self._WAIT_TIMEOUT:
            return MutexResult.TIMEOUT
        raise OSError(f"WaitForSingleObject returned {rc:#x}")

    def release(self) -> None:
        self._win32event.ReleaseMutex(self._handle)

    def close(self) -> None:
        if self._handle is not None:
            self._handle.Close()
            self._handle = None


class _PosixFileLock:
    def __init__(self, name: str, settings: Settings) -> None:
        settings.locks_dir.mkdir(parents=True, exist_ok=True)
        self._path = settings.locks_dir / f"{name}.lock"
        self._fd: int | None = None

    def acquire(self, timeout_s: float) -> MutexResult:
        import fcntl

        fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + max(0.0, timeout_s)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._fd = fd
                return MutexResult.ACQUIRED   # abandonment is detected from the registry
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    return MutexResult.TIMEOUT
                time.sleep(0.05)

    def release(self) -> None:
        import fcntl

        if self._fd is not None:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
            os.close(self._fd)
            self._fd = None

    def close(self) -> None:
        self.release()


def _make_mutex(name: str, settings: Settings) -> Any:
    if sys.platform == "win32":
        return _WindowsNamedMutex(name, settings)
    return _PosixFileLock(name, settings)


# -- lock ----------------------------------------------------------------------

@dataclass(frozen=True)
class GpuOwner:
    worker_uuid: str
    pid: int
    create_time: float
    job_id: str | None
    stage: str | None
    est_vram_mb: int = 0


# What an acquisition came to, for callers that act on it (S1.2c-B admission). ``reason`` stays the human text.
ACQUIRED = "ACQUIRED"          # the lock is held; ``gpu`` is the free-VRAM read it was judged on (None: no figure)
BUSY = "BUSY"                  # another holder kept the mutex for the whole wait
RECOVERING = "RECOVERING"      # still in the previous holder's cooldown (only refused like this with wait=False)
VRAM_LOW = "VRAM_LOW"          # a free-VRAM figure below est_vram_mb + margin; ``gpu`` carries it


@dataclass
class AcquireOutcome:
    acquired: bool
    reason: str
    recovered_from_dead_owner: bool = False
    gpu: GpuInfo | None = None
    code: str = ACQUIRED


@dataclass
class GpuLock:
    """One GPU (index 0 in V1). Use ``acquire`` / ``release`` on one thread."""

    settings: Settings
    engine: Engine
    vram_query: Callable[[], GpuInfo | None] = field(default=query_gpu)
    sleep: Callable[[float], None] = field(default=time.sleep)

    def __post_init__(self) -> None:
        self.name = self.settings.gpu_lock_name
        self._mutex = _make_mutex(self.name, self.settings)
        self._owner: GpuOwner | None = None
        self._stop_heartbeat = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None

    @property
    def held(self) -> bool:
        return self._owner is not None

    def acquire(self, owner: GpuOwner, *, timeout_s: float, wait: bool = True) -> AcquireOutcome:
        """``wait=False`` never blocks after the mutex wait (the GPU readiness probe, S1.2c): a lock still in its
        recovery cooldown is refused instead of waited out, and free VRAM is read once."""
        if self._owner is not None:
            raise RuntimeError("GPU lock is already held by this object")
        result = self._mutex.acquire(timeout_s)
        if result is MutexResult.TIMEOUT:
            return AcquireOutcome(False, "GPU is busy with another job", code=BUSY)
        try:
            outcome = self._after_mutex(owner, abandoned=result is MutexResult.ABANDONED, wait=wait)
        except BaseException:
            self._mutex.release()
            raise
        if not outcome.acquired:
            self._mutex.release()
            return outcome
        self._owner = owner
        self._start_heartbeat()
        return outcome

    def release(self) -> None:
        if self._owner is None:
            return
        self._stop_heartbeat.set()
        if self._heartbeat_thread is not None:
            self._heartbeat_thread.join(timeout=10)
        now = utcnow()
        with write_transaction(self.engine) as conn:
            conn.execute(
                update(_locks)
                .where(_locks.c.lock_name == self.name, _locks.c.owner_worker_uuid == self._owner.worker_uuid)
                .values(state=GpuLockState.RECOVERING.value, released_at=now, updated_at=now)
            )
        self._owner = None
        self._mutex.release()
        log.info("gpu_lock.released", lock=self.name)

    def close(self) -> None:
        self.release()
        self._mutex.close()

    # -- internals -------------------------------------------------------
    def _after_mutex(self, owner: GpuOwner, *, abandoned: bool, wait: bool = True) -> AcquireOutcome:
        row = _load_or_create(self.engine, self.name)
        state = GpuLockState(row["state"])
        # We hold the mutex, so a row still marked LOCKED / STALE means its
        # owner died without releasing (report section T).
        dead_owner = abandoned or state in (GpuLockState.LOCKED, GpuLockState.STALE)
        if dead_owner:
            log.warning("gpu_lock.recovering_from_dead_owner", lock=self.name, previous_pid=row["pid"],
                        previous_job=row["job_id"], os_abandoned=abandoned)
            _set_recovering(self.engine, self.name, utcnow())
            row = _load_or_create(self.engine, self.name)
            state = GpuLockState.RECOVERING

        if state is GpuLockState.RECOVERING:
            released_at = row["released_at"] or utcnow()
            remaining = (released_at + timedelta(seconds=self.settings.gpu_cooldown_s) - utcnow()).total_seconds()
            if remaining > 0:
                if not wait:
                    return AcquireOutcome(False, "GPU is recovering from its previous job", dead_owner,
                                          code=RECOVERING)
                self.sleep(remaining)                                  # spec §54 cooldown

        # An independent ComfyUI process can outlive the worker's mutex owner. Inspect its queue before
        # admitting another GPU job if a durable submission is unresolved. The original owner may reconcile it.
        with self.engine.connect() as conn:
            ports = conn.scalars(select(Job.payload["port"].as_integer()).distinct().where(
                Job.stage == comfy_wire.STAGE, Job.id != owner.job_id,
                Job.result["phase"].as_string().in_(comfy_wire.GPU_PHASES))).all()
        for port in ports:
            try:
                with comfy_wire.Comfy(port) as service:
                    if not any(service.queue().values()):
                        continue
            except comfy_wire.Unavailable:
                pass
            return AcquireOutcome(False, "A ComfyUI GPU task may still be running", dead_owner, code=BUSY)

        need = (owner.est_vram_mb or 0) + self.settings.gpu_vram_margin_mb
        wait_s = self.settings.gpu_recovery_timeout_s if state is GpuLockState.RECOVERING and wait else 0.0
        gpu = self._wait_for_vram(need, wait_s)
        if gpu is not None and gpu.free_mb < need:
            return AcquireOutcome(False, f"not enough free VRAM: {gpu.free_mb} MiB free, {need} MiB needed",
                                  dead_owner, gpu, code=VRAM_LOW)

        now = utcnow()
        with write_transaction(self.engine) as conn:
            conn.execute(
                update(_locks).where(_locks.c.lock_name == self.name).values(
                    state=GpuLockState.LOCKED.value, owner_worker_uuid=owner.worker_uuid, pid=owner.pid,
                    process_create_time=owner.create_time, job_id=owner.job_id, stage=owner.stage,
                    est_vram_mb=owner.est_vram_mb, acquired_at=now, heartbeat_at=now, released_at=None,
                    updated_at=now,
                )
            )
        log.info("gpu_lock.acquired", lock=self.name, job=owner.job_id, stage=owner.stage,
                 free_vram_mb=gpu.free_mb if gpu else None)
        return AcquireOutcome(True, "acquired", dead_owner, gpu)

    def _wait_for_vram(self, need_mb: int, wait_s: float) -> GpuInfo | None:
        """Poll free VRAM until it covers ``need_mb`` or ``wait_s`` passes. None = no NVIDIA GPU."""
        deadline = time.monotonic() + wait_s
        while True:
            gpu = self.vram_query()
            if gpu is None or gpu.free_mb >= need_mb or time.monotonic() >= deadline:
                return gpu
            self.sleep(1.0)

    def _start_heartbeat(self) -> None:
        self._stop_heartbeat.clear()
        owner = self._owner
        assert owner is not None

        def beat() -> None:
            while not self._stop_heartbeat.wait(self.settings.gpu_heartbeat_s):
                try:
                    now = utcnow()
                    with write_transaction(self.engine) as conn:
                        conn.execute(
                            update(_locks)
                            .where(_locks.c.lock_name == self.name,
                                   _locks.c.owner_worker_uuid == owner.worker_uuid)
                            .values(heartbeat_at=now, updated_at=now)
                        )
                except Exception as exc:  # noqa: BLE001 - a missed beat is not fatal
                    log.warning("gpu_lock.heartbeat_failed", error=str(exc))

        self._heartbeat_thread = threading.Thread(target=beat, name="gpu-lock-heartbeat", daemon=True)
        self._heartbeat_thread.start()


# -- registry helpers ------------------------------------------------------------

def _load_or_create(engine: Engine, name: str) -> dict[str, Any]:
    with write_transaction(engine) as conn:
        row = conn.execute(select(_locks).where(_locks.c.lock_name == name)).mappings().first()
        if row is None:
            now = utcnow()
            conn.execute(insert(_locks).values(lock_name=name, state=GpuLockState.AVAILABLE.value, updated_at=now))
            row = conn.execute(select(_locks).where(_locks.c.lock_name == name)).mappings().first()
    return dict(row)


def _set_recovering(engine: Engine, name: str, now: datetime) -> None:
    with write_transaction(engine) as conn:
        conn.execute(
            update(_locks).where(_locks.c.lock_name == name)
            .values(state=GpuLockState.RECOVERING.value, released_at=now, updated_at=now)
        )


@dataclass(frozen=True)
class HungOwner:
    worker_uuid: str | None
    pid: int
    create_time: float
    job_id: str | None


def sweep_gpu_locks(settings: Settings, engine: Engine, *, now: datetime | None = None) -> list[HungOwner]:
    """Move registry rows along the lifecycle; return live owners that stopped beating.

    The supervisor kills the returned workers; the OS then frees the mutex.
    """
    now = now or utcnow()
    stale_before = now - timedelta(seconds=settings.gpu_stale_s)
    cooled_before = now - timedelta(seconds=settings.gpu_cooldown_s)
    hung: list[HungOwner] = []
    with write_transaction(engine) as conn:
        rows = conn.execute(select(_locks)).mappings().all()
        for row in rows:
            state = GpuLockState(row["state"])
            values: dict[str, Any] | None = None
            if state in (GpuLockState.LOCKED, GpuLockState.STALE):
                if not is_alive(row["pid"], row["process_create_time"]):
                    values = {"state": GpuLockState.RECOVERING.value, "released_at": now}
                    log.warning("gpu_lock.owner_dead", lock=row["lock_name"], pid=row["pid"], job=row["job_id"])
                elif row["heartbeat_at"] is None or row["heartbeat_at"] < stale_before:
                    if state is GpuLockState.LOCKED:
                        values = {"state": GpuLockState.STALE.value}
                    hung.append(HungOwner(row["owner_worker_uuid"], row["pid"], row["process_create_time"],
                                          row["job_id"]))
            elif state is GpuLockState.RECOVERING:
                if row["released_at"] is None or row["released_at"] < cooled_before:
                    values = {"state": GpuLockState.AVAILABLE.value}
            if values is not None:
                conn.execute(update(_locks).where(_locks.c.lock_name == row["lock_name"])
                             .values(updated_at=now, **values))
    return hung


def gpu_lock_status(engine: Engine) -> list[dict[str, Any]]:
    """Registry rows for the dashboard (spec §53)."""
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(_locks).order_by(_locks.c.lock_name)).mappings().all()]
