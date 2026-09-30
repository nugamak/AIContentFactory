"""Process containers: every worker and its ffmpeg children die together (spec §55).

Windows: one Job Object per worker process, with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
Processes started by a process in the job join it automatically, so ffmpeg
children of a worker are covered. Only the supervisor holds the job handle
(it is not inheritable): closing it after a worker died kills what the
worker left behind, and when the supervisor exits or crashes the OS closes
every handle and kills every tree: no orphan ffmpeg.exe or python.exe
(report section C).
The job also sets BELOW_NORMAL priority and limits CPU affinity for every
process inside it (spec §153), ffmpeg included.

POSIX (CI and a future VPS): each worker leads its own process group, which
terminate_all() kills. PR_SET_PDEATHSIG on Linux kills a direct child when
the supervisor dies; grandchildren are only covered by terminate_all().
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from typing import Any

from factory.backend.core.logging import get_logger

log = get_logger(__name__)

_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_QUOTA = 0x0100
_JOB_OBJECT_ASSIGN_PROCESS = 0x0001
_JOB_OBJECT_QUERY = 0x0004

# Name of the worker's own Job Object, passed in its environment (Windows).
JOB_NAME_ENV = "AICF_JOB_OBJECT"


def affinity_mask(total_cores: int, max_cores: int) -> int | None:
    """Mask of the highest ``max_cores`` logical CPUs, or None if no limit is needed.

    Core 0 handles most interrupts on Windows, so the lowest cores stay free
    for the desktop and the control plane.
    """
    if max_cores <= 0 or total_cores <= max_cores:
        return None
    return ((1 << max_cores) - 1) << (total_cores - max_cores)


class ProcessContainer:
    kills_on_close: bool = False

    def popen_kwargs(self) -> dict[str, Any]:
        raise NotImplementedError

    def env(self) -> dict[str, str]:
        """Extra environment for the process started in this container."""
        return {}

    def add(self, proc: subprocess.Popen) -> None:
        raise NotImplementedError

    def terminate_all(self, exit_code: int = 1) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


class WindowsJobContainer(ProcessContainer):
    kills_on_close = True

    def __init__(self, *, below_normal: bool = True, max_cores: int = 10) -> None:
        import win32job  # type: ignore[import-not-found]

        from factory.backend.core.ids import new_ulid

        self._win32job = win32job
        self.name = f"AIContentFactory.Worker.{new_ulid()}"
        self._job = win32job.CreateJobObject(None, self.name)
        info = win32job.QueryInformationJobObject(self._job, win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self._job, win32job.JobObjectExtendedLimitInformation, info)
        self._apply_scheduling_limits(below_normal=below_normal, max_cores=max_cores)

    def _apply_scheduling_limits(self, *, below_normal: bool, max_cores: int) -> None:
        # Optional: kill-on-close must work even if these limits are refused
        # (e.g. the supervisor itself runs inside a restrictive job).
        import psutil
        import win32process  # type: ignore[import-not-found]

        win32job = self._win32job
        try:
            info = win32job.QueryInformationJobObject(self._job, win32job.JobObjectExtendedLimitInformation)
            basic = info["BasicLimitInformation"]
            if below_normal:
                basic["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_PRIORITY_CLASS
                basic["PriorityClass"] = win32process.BELOW_NORMAL_PRIORITY_CLASS
            mask = affinity_mask(psutil.cpu_count(logical=True) or 1, max_cores)
            if mask is not None:
                basic["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_AFFINITY
                basic["Affinity"] = mask
            win32job.SetInformationJobObject(self._job, win32job.JobObjectExtendedLimitInformation, info)
        except Exception as exc:  # noqa: BLE001
            log.warning("job_object.scheduling_limits_refused", error=str(exc))

    def popen_kwargs(self) -> dict[str, Any]:
        # A new process group keeps Ctrl+C in the console from hitting workers
        # directly; the supervisor stops them in order (spec §149).
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        return {"creationflags": flags}

    def env(self) -> dict[str, str]:
        return {JOB_NAME_ENV: self.name}

    def add(self, proc: subprocess.Popen) -> None:
        import win32api  # type: ignore[import-not-found]

        handle = win32api.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, proc.pid)
        try:
            self._win32job.AssignProcessToJobObject(self._job, handle)
        finally:
            win32api.CloseHandle(handle)

    def terminate_all(self, exit_code: int = 1) -> None:
        self._win32job.TerminateJobObject(self._job, exit_code)

    def close(self) -> None:
        # Closing the last handle kills everything still inside (kill-on-close).
        if self._job is not None:
            self._job.Close()
            self._job = None


class PosixGroupContainer(ProcessContainer):
    kills_on_close = False

    def __init__(self, *, below_normal: bool = True, max_cores: int = 10) -> None:
        self._below_normal = below_normal
        self._max_cores = max_cores
        self._procs: list[subprocess.Popen] = []

    def popen_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"start_new_session": True}
        if sys.platform.startswith("linux"):
            kwargs["preexec_fn"] = _linux_die_with_parent
        return kwargs

    def add(self, proc: subprocess.Popen) -> None:
        import psutil

        self._procs.append(proc)
        try:
            p = psutil.Process(proc.pid)
            if self._below_normal:
                p.nice(10)
            mask = affinity_mask(psutil.cpu_count(logical=True) or 1, self._max_cores)
            if mask is not None and hasattr(p, "cpu_affinity"):
                p.cpu_affinity([i for i in range(mask.bit_length()) if mask >> i & 1])
        except Exception as exc:  # noqa: BLE001
            log.warning("process_group.scheduling_limits_refused", pid=proc.pid, error=str(exc))

    def terminate_all(self, exit_code: int = 1) -> None:
        for proc in self._procs:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        deadline = time.monotonic() + 5
        for proc in self._procs:
            try:
                proc.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        self._procs = [p for p in self._procs if p.poll() is None]

    def close(self) -> None:
        self.terminate_all()


def _linux_die_with_parent() -> None:  # pragma: no cover - runs in the child
    import ctypes

    pr_set_pdeathsig = 1
    ctypes.CDLL("libc.so.6", use_errno=True).prctl(pr_set_pdeathsig, signal.SIGKILL)


def create_container(*, below_normal: bool = True, max_cores: int = 10) -> ProcessContainer:
    if sys.platform == "win32":
        return WindowsJobContainer(below_normal=below_normal, max_cores=max_cores)
    return PosixGroupContainer(below_normal=below_normal, max_cores=max_cores)


def ensure_in_own_container() -> None:
    """Called by a worker after the handshake, before it starts any child.

    The supervisor assigns the worker to its job right after spawning it. If
    something put a different process between the two (e.g. a venv
    redirector python.exe), the real worker would run outside the job; here
    it joins the job itself. The job handle is closed again at once: a handle
    held inside the job would keep kill-on-close from ever firing.
    Raises if the job cannot be opened, so the worker never runs unprotected.
    """
    name = os.environ.get(JOB_NAME_ENV)
    if sys.platform != "win32" or not name:
        return
    import win32api  # type: ignore[import-not-found]
    import win32job  # type: ignore[import-not-found]

    job = win32job.OpenJobObject(_JOB_OBJECT_ASSIGN_PROCESS | _JOB_OBJECT_QUERY, False, name)
    try:
        me = win32api.GetCurrentProcess()
        if not win32job.IsProcessInJob(me, job):
            win32job.AssignProcessToJobObject(job, me)
            log.warning("job_object.self_assigned", job=name)
    finally:
        job.Close()
