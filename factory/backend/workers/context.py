"""What a job handler gets: its lease, a cancel flag, a temp folder and the GPU."""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from factory.backend.core.gpu import GpuInfo, query_gpu
from factory.backend.core.process import ProcessIdentity
from factory.backend.jobs.queue import Lease
from factory.backend.jobs.retry import JobError
from factory.backend.jobs.states import ErrorClass
from factory.backend.settings import Settings
from factory.backend.workers import progress as progress_mod
from factory.backend.workers.gpu_lock import AcquireOutcome, GpuLock, GpuOwner


class JobCancelled(JobError):
    """The lease was lost or the job was cancelled; stop and write nothing."""

    error_class = ErrorClass.TRANSIENT


class ResourceUnavailable(Exception):
    """The job cannot run now (GPU busy, not enough VRAM). It goes to WAITING_RESOURCE.

    ``code`` and ``gpu`` say why, for a handler that acts on it (the GPU lock's outcome code and the free-VRAM read
    it was judged on, S1.2c-B admission); the runner only uses ``reason`` and ``retry_after_s``."""

    def __init__(self, reason: str, retry_after_s: float = 30.0, *, code: str | None = None,
                 gpu: GpuInfo | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_s = retry_after_s
        self.code = code
        self.gpu = gpu


Handler = Callable[["JobContext"], "dict[str, Any] | None"]


@dataclass
class JobContext:
    lease: Lease
    settings: Settings
    engine: Engine
    worker_uuid: str
    identity: ProcessIdentity
    cancel: threading.Event = field(default_factory=threading.Event)
    _progress: progress_mod.ProgressWriter | None = field(default=None, init=False, repr=False)

    @property
    def payload(self) -> dict[str, Any]:
        return self.lease.payload

    @property
    def temp_dir(self) -> Path:
        """data/temp/<job_id>/ — the only place a job writes intermediate files (report section AA)."""
        path = self.settings.temp_dir / self.lease.job_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def attempt_dir(self) -> Path:
        """data/temp/<job_id>/<token[:8]>/ — the directory of this attempt only (progress.json lives here)."""
        path = progress_mod.attempt_dir(self.settings, self.lease.job_id, self.lease.token)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def report_progress(self, *, status: str = "RUNNING", deadline_in_s: float | None = None,
                        counters: dict[str, float] | None = None) -> None:
        """Record progress for the watchdog (atomic replace of progress.json). Cheap; call it as work completes.

        It carries this execution's identity, so progress can never be mistaken for another attempt's."""
        if self._progress is None:
            execution = progress_mod.Execution(self.lease.job_id, self.lease.token, self.worker_uuid,
                                               self.identity.pid, self.identity.create_time)
            self._progress = progress_mod.ProgressWriter(self.attempt_dir / progress_mod.FILE_NAME, execution,
                                                         self.lease.stage)
        self._progress.update(status=status, deadline_in_s=deadline_in_s, counters=counters)

    def check_cancelled(self) -> None:
        if self.cancel.is_set():
            raise JobCancelled(f"job {self.lease.job_id} cancelled")

    def wait(self, seconds: float) -> None:
        """Sleep that wakes up on cancellation."""
        if self.cancel.wait(seconds):
            self.check_cancelled()

    @contextmanager
    def gpu(self, *, timeout_s: float = 5.0, vram_timeout_s: float | None = None) -> Iterator[AcquireOutcome]:
        """Hold the GPU for the block, or raise ResourceUnavailable (spec §50). ``vram_timeout_s`` bounds each
        free-VRAM read made while the mutex is held (nvidia-smi's own default otherwise)."""
        if vram_timeout_s is None:
            lock = GpuLock(self.settings, self.engine)
        else:
            lock = GpuLock(self.settings, self.engine, vram_query=functools.partial(query_gpu, timeout_s=vram_timeout_s))
        owner = GpuOwner(self.worker_uuid, self.identity.pid, self.identity.create_time, self.lease.job_id,
                         self.lease.stage, self.lease.est_vram_mb or 0)
        try:
            outcome = lock.acquire(owner, timeout_s=timeout_s)
            if not outcome.acquired:
                raise ResourceUnavailable(outcome.reason, code=outcome.code, gpu=outcome.gpu)
            try:
                yield outcome
            finally:
                lock.release()
        finally:
            lock.close()
