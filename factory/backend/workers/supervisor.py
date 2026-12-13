"""Supervisor: starts, watches and stops worker processes (report sections B, C).

* Each worker process runs in its own container (Windows Job Object with
  kill-on-close). If a worker dies, closing its job kills the children it
  left behind (ffmpeg); if the supervisor dies, the OS closes every job
  handle and the whole tree dies (spec §55).
* Pools: CPU / NET / PUB / AI workers are kept running; a GPU worker is
  started only when a GPU job is ready and exits after one job (spec §49).
* Each tick runs recovery: dead workers, expired leases, GPU lock sweep. A
  live worker that holds the GPU but stopped its heartbeat is killed.
* Each tick (throttled) also runs Discovery housekeeping: stale runs, the
  retention purge job and scheduled profile runs (discovery/maintenance.py).
* Kill switch (spec §148): no new leases, no new workers, no housekeeping; with
  ``cancel_active`` the running workers are terminated and their jobs go
  back to the queue with their state preserved.
* Safe shutdown (spec §149): stop leasing, ask workers to stop, wait the
  grace period, terminate what is left, reclaim leases, sweep locks.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from sqlalchemy import Engine, select

from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.core.process import CREATE_TIME_TOLERANCE_S, ProcessIdentity, identify, is_alive, kill_tree
from factory.backend.database.models import Job
from factory.backend.jobs.control import get_kill_switch
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import LEASABLE, ResourceClass
from factory.backend.settings import Settings
from factory.backend.workers import registry
from factory.backend.workers.gpu_probe import GpuProbeScheduler, probe_ttl_s, reset_probe
from factory.backend.workers.jobobject import ProcessContainer, create_container
from factory.backend.workers.recovery import RecoveryReport, recover
from factory.backend.workers.watchdog import AsrWatchdog

log = get_logger(__name__)

GPU_IDLE_EXIT_S = 10.0
MAX_RESTART_BACKOFF_S = 60.0


@dataclass
class Slot:
    kind: ResourceClass
    index: int
    proc: subprocess.Popen | None = None
    container: ProcessContainer | None = None
    stderr: IO[bytes] | None = None
    failures: int = 0
    next_spawn_at: float = 0.0
    stopped_on_purpose: bool = False       # the watchdog killed it: reap without restart backoff (plan §7.3)

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None


@dataclass
class Supervisor:
    settings: Settings
    engine: Engine
    python: str = field(default_factory=lambda: worker_python())

    def __post_init__(self) -> None:
        s = self.settings
        pools = {ResourceClass.CPU: s.cpu_workers, ResourceClass.NET: s.net_workers,
                 ResourceClass.PUB: s.pub_workers, ResourceClass.AI: s.ai_workers}
        self.slots = [Slot(kind, i) for kind, n in pools.items() for i in range(n)]
        self.gpu_slot = Slot(ResourceClass.GPU, 0) if s.gpu_enabled else None
        self.started = False
        self.shutting_down = False
        self._killed_for_switch = False
        from factory.backend.discovery.maintenance import Maintenance

        self.maintenance = Maintenance(s, self.engine)
        self.watchdog = AsrWatchdog(self.engine, s, self._terminate_for_watchdog)      # G7
        self.probe = GpuProbeScheduler(s, self.engine, env=lambda: worker_env(s))       # G11

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> RecoveryReport:
        self.settings.ensure_dirs()
        report = recover(self.settings, self.engine, remove_tmp=True)
        self._kill_hung(report)
        self.started = True
        # A record left by a previous process is forgotten before the first maintenance pass can read it: nothing may
        # terminalize a GPU job until a probe of THIS process has completed (plan G11).
        reset_probe(self.engine, ttl_s=probe_ttl_s(self.settings))
        self.probe.maybe_start()          # G11: routing never waits for a GPU worker to exist
        log.info("supervisor.started", pid=os.getpid(), slots=[f"{s.kind.value}{s.index}" for s in self.slots])
        return report

    def run(self, stop: threading.Event) -> None:
        self.start()
        try:
            self.tick()
            while not stop.wait(self.settings.supervisor_tick_s):
                self.tick()
        finally:
            self.shutdown()

    def tick(self) -> None:
        # Reap first: it closes the containers of workers that exited, so their
        # children die before recovery hands the leases to someone else.
        for slot in self._all_slots():
            self._reap(slot)
        report = recover(self.settings, self.engine, remove_tmp=False)
        self._kill_hung(report)
        self.watchdog.tick()              # G7: a stalled ASR job is killed even while the kill switch is engaged
        if self.shutting_down:
            return
        switch = get_kill_switch(self.engine)
        if switch.get("engaged"):
            if switch.get("cancel_active") and not self._killed_for_switch:
                self.terminate_workers("kill switch with cancel_active")
                self._killed_for_switch = True
            return
        self._killed_for_switch = False
        # Reuse only slots cleared by _reap, which closes the previous worker's container.
        for slot in self.slots:
            if slot.proc is None:
                self._spawn(slot)
        if self.gpu_slot is not None and self.gpu_slot.proc is None and self._gpu_work_ready():
            self._spawn(self.gpu_slot, "--idle-exit", str(GPU_IDLE_EXIT_S))
        self.probe.maybe_start()
        self.maintenance.tick()      # housekeeping: Discovery retention / scheduled runs, S1 N3 + sweeps

    def shutdown(self, grace_s: float | None = None) -> None:
        grace_s = self.settings.shutdown_grace_s if grace_s is None else grace_s
        self.shutting_down = True
        asked = registry.request_stop(self.engine)
        log.info("supervisor.shutdown", workers_asked=asked, grace_s=grace_s)
        deadline = time.monotonic() + grace_s
        # A newly spawned child can register after the first request. Recheck
        # only our still-starting processes during the same bounded grace period.
        pending = {identity for slot in self._all_slots() if slot.proc and slot.running
                   and (identity := identify(slot.proc.pid)) is not None}
        while any(slot.running for slot in self._all_slots()) and time.monotonic() < deadline:
            if pending:
                for row in registry.live_workers(self.engine):
                    owner = next((p for p in pending if _same_process(p, row["pid"], row["process_create_time"])), None)
                    if owner is not None:
                        if row["stop_requested_at"] is None:
                            registry.request_stop(self.engine, [row["worker_uuid"]])
                        pending.remove(owner)
            time.sleep(0.2)
        if any(slot.running for slot in self._all_slots()):
            self.terminate_workers("shutdown grace period over")
        for slot in self._all_slots():
            self._reap(slot)
        recover(self.settings, self.engine, remove_tmp=False)   # reclaim leases, release lock rows
        log.info("supervisor.stopped")

    def terminate_workers(self, reason: str) -> None:
        """Kill every worker tree; their jobs go back to the queue without losing an attempt."""
        log.warning("supervisor.terminate_workers", reason=reason)
        ours = registry.live_workers(self.engine)
        # Identify our worker processes while they still run, so that the exits
        # seen below can be matched to their registry rows (PID + create time).
        identities = {(s.kind, s.index): identify(s.proc.pid) for s in self._all_slots() if s.running and s.proc}
        for slot in self._all_slots():
            if slot.container is not None:
                slot.container.terminate_all()
        exited: list[ProcessIdentity] = []
        for slot in self._all_slots():
            if slot.proc is not None:
                try:
                    slot.proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    slot.proc.kill()
                    try:
                        slot.proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        log.error("supervisor.worker_did_not_exit", kind=slot.kind.value, slot=slot.index,
                                  pid=slot.proc.pid)
                identity = identities.get((slot.kind, slot.index))
                if identity is not None and slot.proc.returncode is not None:
                    exited.append(identity)
                self._reap(slot, stopped_on_purpose=True)
        queue = JobQueue(self.engine, lease_ttl_s=self.settings.lease_ttl_s)
        for worker in ours:
            # A finished wait() is the OS reporting the exit. is_alive() alone is
            # not enough: on Windows the PID can still look alive for a moment
            # after the exit, and the job would later be reclaimed as a crash,
            # losing an attempt.
            if (any(_same_process(i, worker["pid"], worker["process_create_time"]) for i in exited)
                    or not is_alive(worker["pid"], worker["process_create_time"])):
                registry.mark_finished(self.engine, worker["worker_uuid"], registry.WorkerState.STOPPED)
                queue.release_owned_by(worker["worker_uuid"], reason=f"worker stopped by the factory: {reason}")
        recover(self.settings, self.engine, remove_tmp=False)

    def worker_pids(self) -> dict[str, int]:
        return {f"{s.kind.value}{s.index}": s.proc.pid for s in self._all_slots() if s.running and s.proc}

    # -- internals ------------------------------------------------------------
    def _all_slots(self) -> list[Slot]:
        return [*self.slots, *([self.gpu_slot] if self.gpu_slot else [])]

    def _gpu_work_ready(self) -> bool:
        with self.engine.connect() as conn:
            return conn.execute(
                select(Job.id).where(
                    Job.resource_class == ResourceClass.GPU.value,
                    Job.state.in_([s.value for s in LEASABLE]),
                    Job.next_attempt_at <= utcnow(),
                ).limit(1)
            ).first() is not None

    def _spawn(self, slot: Slot, *extra: str) -> None:
        if time.monotonic() < slot.next_spawn_at or not self.started:
            return
        # Portable Python ignores PYTHONDONTWRITEBYTECODE in isolated mode.
        # Preserve the launcher’s -B from interpreter startup, including encodings.
        flags = ["-B"] if sys.dont_write_bytecode else []
        cmd = [self.python, *flags, "-m", "factory.backend.workers.runner", "--kind", slot.kind.value,
               "--slot", str(slot.index), "--handshake", *extra]
        self.settings.logs_dir.mkdir(parents=True, exist_ok=True)
        container = create_container(max_cores=self.settings.worker_max_cores)
        stderr = open(self.settings.logs_dir / f"worker-{slot.kind.value.lower()}-{slot.index}.stderr.log", "ab")
        try:
            proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr,
                cwd=self.settings.project_root, env={**worker_env(self.settings), **container.env()},
                **container.popen_kwargs(),
            )
        except BaseException:
            container.close()
            stderr.close()
            raise
        try:
            container.add(proc)
            assert proc.stdin is not None
            proc.stdin.write(b"go\n")       # only now may the worker start children (see runner)
            proc.stdin.flush()
        except BaseException:
            proc.kill()
            proc.wait()
            container.close()
            stderr.close()
            raise
        slot.proc, slot.container, slot.stderr = proc, container, stderr
        log.info("supervisor.spawned", kind=slot.kind.value, slot=slot.index, pid=proc.pid)

    def _reap(self, slot: Slot, *, stopped_on_purpose: bool = False) -> None:
        if slot.proc is None or slot.proc.poll() is None:
            return
        code = slot.proc.returncode
        stopped_on_purpose = stopped_on_purpose or slot.stopped_on_purpose
        if slot.container is not None:
            slot.container.close()          # kills children the worker left behind (ffmpeg)
        if slot.proc.stdin is not None:
            try:
                slot.proc.stdin.close()
            except OSError:
                pass
        if slot.stderr is not None:
            slot.stderr.close()
        if code == 0 or stopped_on_purpose or self.shutting_down or self._killed_for_switch:
            slot.failures = 0
        else:
            slot.failures += 1
            delay = min(MAX_RESTART_BACKOFF_S, 2.0 ** slot.failures)
            slot.next_spawn_at = time.monotonic() + delay
            log.warning("supervisor.worker_exited", kind=slot.kind.value, slot=slot.index, code=code,
                        restart_in_s=delay)
        slot.proc, slot.container, slot.stderr = None, None, None
        slot.stopped_on_purpose = False

    def _terminate_for_watchdog(self, pid: int, create_time: float) -> bool:
        """Kill the worker tree for the watchdog. The slot's Job Object is used only when the slot's process is
        the one the watchdog verified (PID + create time); otherwise ``kill_tree`` re-checks the identity itself."""
        for slot in self._all_slots():
            if slot.proc is not None and slot.proc.pid == pid and slot.container is not None:
                identity = identify(pid)
                if identity is not None and _same_process(identity, pid, create_time):
                    slot.stopped_on_purpose = True
                    slot.container.terminate_all()
                    return True
        return kill_tree(pid, create_time)

    def _kill_hung(self, report: RecoveryReport) -> None:
        for owner in report.hung_gpu_owners:
            log.error("supervisor.kill_hung_gpu_owner", pid=owner.pid, job=owner.job_id)
            kill_tree(owner.pid, owner.create_time)


def _same_process(identity: ProcessIdentity, pid: int, create_time: float) -> bool:
    return identity.pid == pid and abs(identity.create_time - create_time) <= CREATE_TIME_TOLERANCE_S


def worker_python() -> str:
    """The interpreter that runs workers.

    In a Windows venv, python.exe is a redirector that starts the base
    python.exe as a second process, so the PID the supervisor sees would not
    be the worker. Like multiprocessing (bpo-35797), start the base
    interpreter directly; __PYVENV_LAUNCHER__ (see worker_env) keeps the venv.
    """
    base = getattr(sys, "_base_executable", None)
    if (sys.platform == "win32" and base and sys.prefix != sys.base_prefix
            and os.path.normcase(base) != os.path.normcase(sys.executable) and os.path.isfile(base)):
        return base
    return sys.executable


def worker_env(settings: Settings) -> dict[str, str]:
    """Environment for a worker: UTF-8 I/O, the venv and the supervisor's exact settings."""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if worker_python() != sys.executable:
        env["__PYVENV_LAUNCHER__"] = sys.executable
    for name, value in settings.model_dump().items():
        if value is None:
            continue
        env[f"FACTORY_{name.upper()}"] = _env_value(value)
    return env


def _env_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Path):
        return str(value)
    return str(value)
