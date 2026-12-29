"""Worker process: lease -> run -> heartbeat -> result (report sections C, Q).

Started by the supervisor as ``python -m factory.backend.workers.runner``.
With ``--handshake`` it waits for "go" on stdin before doing anything, which
the supervisor sends only after the process is inside the Job Object, so no
child (ffmpeg) can be started outside it. If the supervisor dies first, stdin
closes and the worker exits.

A GPU worker runs exactly one job and exits (spec §49): the OS frees all
VRAM with the process. A CPU worker does the same after a job of a one-shot
stage (``asr_runtime.ONE_SHOT_STAGES``, plan §7.3); other CPU jobs are unchanged.
While a watched (ASR) stage runs, the system is asked not to sleep and the job's
progress channel is opened (S1.2b).

A process that ran a one-shot (native ASR) job ends with ``os._exit`` once its
registry row is STOPPED, the engine disposed and the logs flushed: no interpreter
teardown runs, so no CTranslate2 / CUDA object is destroyed after a GPU failure
(DECISIONS S1.2c-B-EXIT).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import NoReturn

from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from factory.backend.core.ids import utcnow
from factory.backend.core.logging import configure_logging, get_logger
from factory.backend.core.process import ProcessIdentity, current_identity
from factory.backend.database.base import make_engine
from factory.backend.jobs.queue import YOUTUBE_UPLOAD_STAGE, JobQueue, Lease, LeaseLost
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.settings import Settings, get_settings
from factory.backend.workers import registry
from factory.backend.workers.asr_runtime import ONE_SHOT_STAGES, WATCHED_STAGES
from factory.backend.workers.context import Handler, JobCancelled, JobContext, ResourceUnavailable
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.jobobject import ensure_in_own_container
from factory.backend.workers.power import SleepGuard, default_guard, prevent_sleep
from factory.backend.workers.registry import WorkerState

log = get_logger(__name__)

EXIT_OK = 0
EXIT_NO_HANDSHAKE = 3


@dataclass
class Worker:
    settings: Settings
    engine: Engine
    kind: ResourceClass
    max_jobs: int | None = None
    idle_exit_s: float | None = None
    handlers: dict[str, Handler] = field(default_factory=load_handlers)
    sleep_guard: SleepGuard = field(default_factory=default_guard)

    def __post_init__(self) -> None:
        self.queue = JobQueue(self.engine, lease_ttl_s=self.settings.lease_ttl_s,
                              retry_base_s=self.settings.retry_base_s, retry_cap_s=self.settings.retry_cap_s)
        self.identity: ProcessIdentity = current_identity()
        self.uuid = registry.register_worker(self.engine, self.kind.value, self.identity)
        self.stop = threading.Event()
        self.native_touched = False                 # a one-shot (native ASR) job ran in this process
        self._lease: Lease | None = None
        self._cancel: threading.Event | None = None
        self._lock = threading.Lock()

    # -- main loop --------------------------------------------------------
    def run(self, *, job_id: str | None = None) -> int:
        log.info("worker.started", worker=self.uuid, kind=self.kind.value, pid=self.identity.pid)
        beat = threading.Thread(target=self._heartbeat_loop, name="worker-heartbeat", daemon=True)
        beat.start()
        done = 0
        idle_since = time.monotonic()
        # A Discovery desktop session cannot consume previously queued provider jobs.
        excluded_net = None
        allowed = None
        if self.kind == ResourceClass.PUB and self.settings.desktop_social_mock_only:
            from factory.backend.jobs.social_journal import STAGE as mock_stage
            allowed = (mock_stage,)
        if self.kind == ResourceClass.NET:
            if not self.settings.media_generation_enabled:
                from factory.backend.services.media_generation import STAGE as excluded_net
            if self.settings.desktop_discovery_only:
                from factory.backend.discovery import acquisition, runs
                allowed = (runs.STAGE, acquisition.STAGE)
            if self.settings.desktop_replicate_only:
                from factory.backend.services.daily_prediction import STAGE
                # Contradictory inherited restrictions must never widen a lease.
                from factory.backend.services.media_generation import STAGE as generate
                scopes = (STAGE, generate) if self.settings.media_generation_enabled else (STAGE,)
                allowed = scopes if allowed is None else ()
            from factory.backend.services.studio_meta import STAGE as meta_stage
            if self.settings.meta_video_session:
                allowed = (meta_stage,) if allowed is None and not self.settings.media_generation_enabled else ()
            elif allowed is None:
                # A normal NET session must never claim a saved external Studio request.
                excluded_net = (excluded_net, meta_stage) if excluded_net else meta_stage
        try:
            while not self.stop.is_set():
                try:
                    # A general PUB worker has no interactive upload grant. Leave those jobs for the bound worker.
                    exclude = YOUTUBE_UPLOAD_STAGE if self.kind == ResourceClass.PUB and YOUTUBE_UPLOAD_STAGE not in self.handlers else excluded_net
                    lease = self.queue.lease(self.uuid, self.kind, job_id=job_id, exclude_stage=exclude,
                                             allowed_stages=allowed)
                except OperationalError as exc:        # SQLITE_BUSY beyond busy_timeout: try again
                    log.warning("worker.lease_failed", error=str(exc))
                    lease = None
                if lease is None:
                    if self.idle_exit_s is not None and time.monotonic() - idle_since >= self.idle_exit_s:
                        break
                    self.stop.wait(self.settings.worker_poll_s)
                    continue
                self._run_one(lease)
                done += 1
                idle_since = time.monotonic()
                if self.max_jobs is not None and done >= self.max_jobs:
                    break
                if lease.stage in ONE_SHOT_STAGES:      # a native ASR job leaves its memory behind: recycle
                    log.info("worker.one_shot_exit", worker=self.uuid, stage=lease.stage)
                    break
        finally:
            self.stop.set()
            beat.join(timeout=self.settings.heartbeat_s + 5)
            registry.mark_finished(self.engine, self.uuid, WorkerState.STOPPED, exit_code=EXIT_OK)
            log.info("worker.stopped", worker=self.uuid, jobs=done)
        return EXIT_OK

    def _run_one(self, lease: Lease) -> None:
        bound = log.bind(worker=self.uuid, job=lease.job_id, stage=lease.stage, attempt=lease.attempt)
        if lease.stage in ONE_SHOT_STAGES:
            self.native_touched = True              # before the handler: it may load a native runtime
        cancel = threading.Event()
        with self._lock:
            self._lease, self._cancel = lease, cancel
        registry.set_state(self.engine, self.uuid, WorkerState.BUSY, job_id=lease.job_id)
        try:
            try:
                self.queue.start(lease)
            except LeaseLost:
                bound.warning("job.lease_lost_before_start")
                return
            handler = self.handlers.get(lease.stage)
            ctx = JobContext(lease, self.settings, self.engine, self.uuid, self.identity, cancel)
            bound.info("job.started")
            watched = lease.stage in WATCHED_STAGES
            try:
                if handler is None:
                    raise PermanentJobError(f"no handler for stage {lease.stage!r}")
                with prevent_sleep(self.sleep_guard) if watched else nullcontext():
                    if watched:
                        self._open_progress(ctx, bound)
                    result = handler(ctx)
                ctx.check_cancelled()
                state = self.queue.complete(lease, result)
                bound.info("job.completed" if state == JobState.COMPLETED else "job.publish_status_unknown")
            except ResourceUnavailable as exc:
                state = self.queue.defer(lease, exc.retry_after_s, reason=exc.reason)
                if state == JobState.WAITING_RESOURCE:
                    bound.info("job.deferred", reason=exc.reason)
                else:
                    bound.info("job.publication_outcome", new_state=state.value)
            except (JobCancelled, LeaseLost):
                bound.warning("job.cancelled_or_lease_lost")
            except Exception as exc:  # noqa: BLE001 - every failure is recorded on the job
                try:
                    state = self.queue.fail(lease, exc)
                    bound.warning("job.failed", error=f"{type(exc).__name__}: {exc}", new_state=state.value)
                except LeaseLost:
                    bound.warning("job.failed_after_lease_lost", error=str(exc))
        finally:
            with self._lock:
                self._lease, self._cancel = None, None
            registry.set_state(self.engine, self.uuid, WorkerState.IDLE)

    @staticmethod
    def _open_progress(ctx: JobContext, bound) -> None:
        """The first progress record: the watchdog measures the model-load grace from the database, but a file
        that names this execution lets it tell a slow start from a missing one. Never fails the job."""
        try:
            ctx.report_progress(status="STARTING")
        except OSError as exc:
            bound.warning("job.progress_unwritable", error=type(exc).__name__)

    # -- heartbeat thread ---------------------------------------------------
    def _heartbeat_loop(self) -> None:
        while not self.stop.wait(self.settings.heartbeat_s):
            try:
                if registry.beat(self.engine, self.uuid):
                    log.info("worker.stop_requested", worker=self.uuid)
                    self.stop.set()                    # finish the current job, lease nothing new
                with self._lock:
                    lease, cancel = self._lease, self._cancel
                if lease is not None and cancel is not None:
                    try:
                        self.queue.heartbeat(lease)
                    except LeaseLost:
                        log.warning("job.lease_lost", job=lease.job_id)
                        cancel.set()
            except Exception as exc:  # noqa: BLE001 - a missed beat is not fatal; the TTL covers several
                log.warning("worker.heartbeat_failed", error=f"{type(exc).__name__}: {exc}",
                            at=utcnow().isoformat())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory-worker")
    parser.add_argument("--kind", required=True, choices=[c.value for c in ResourceClass])
    parser.add_argument("--slot", type=int, default=0)
    parser.add_argument("--max-jobs", type=int)
    parser.add_argument("--idle-exit", type=float, help="exit after this many idle seconds")
    parser.add_argument("--handshake", action="store_true", help="wait for 'go' on stdin first")
    args = parser.parse_args(argv)

    if args.handshake and sys.stdin.readline().strip() != "go":
        return EXIT_NO_HANDSHAKE
    ensure_in_own_container()

    settings = get_settings()
    configure_logging(settings.logs_dir, settings.log_level, filename=f"worker-{args.kind.lower()}-{args.slot}.jsonl")
    kind = ResourceClass(args.kind)
    max_jobs = 1 if kind is ResourceClass.GPU else args.max_jobs   # spec §49: one job per GPU process
    engine = make_engine(settings.db_url)
    try:
        worker = Worker(settings, engine, kind, max_jobs=max_jobs, idle_exit_s=args.idle_exit)
        code = worker.run()
    finally:
        engine.dispose()
    return finish(worker, code)


def finish(worker: Worker, code: int) -> int:
    """The process's last step, after ``run`` returned and the engine was disposed (DECISIONS S1.2c-B-EXIT)."""
    if worker.native_touched:
        exit_without_teardown(code)
    return code


def exit_without_teardown(code: int) -> NoReturn:
    """End a process that ran a native ASR job. Its registry row is STOPPED and its engine disposed already; the
    logging handlers and the standard streams are flushed, then the process leaves without interpreter teardown."""
    logging.shutdown()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError):
            continue
    os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
