"""Process identity that survives PID reuse (spec §52, report section U).

Windows reuses PIDs quickly, so a PID alone does not say that the process we
recorded is still running. A process is the same one only if its PID exists
and its creation time matches the recorded one within a tolerance.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import psutil

CREATE_TIME_TOLERANCE_S = 1.0


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    create_time: float   # epoch seconds, as psutil reports it


def identify(pid: int) -> ProcessIdentity | None:
    try:
        return ProcessIdentity(pid, psutil.Process(pid).create_time())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None


def current_identity() -> ProcessIdentity:
    identity = identify(os.getpid())
    assert identity is not None
    return identity


def is_alive(pid: int | None, create_time: float | None, *, tolerance_s: float = CREATE_TIME_TOLERANCE_S) -> bool:
    """True only if ``pid`` runs and was created at ``create_time`` (± tolerance)."""
    if pid is None or create_time is None:
        return False
    # On Windows an exited process stays visible (with its create time) while
    # anyone still holds a handle to it, e.g. the supervisor's Popen object.
    # pid_exists checks the exit code (STILL_ACTIVE) there, so it catches that,
    # but only after a short window: right after the exit it can still report
    # the PID (psutil's own Process.wait() polls for this). A caller that saw
    # the exit itself (Popen.wait) should trust that instead.
    if not psutil.pid_exists(pid):
        return False
    try:
        proc = psutil.Process(pid)
        if proc.status() == psutil.STATUS_ZOMBIE:
            return False
        return abs(proc.create_time() - create_time) <= tolerance_s
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return False
    except psutil.AccessDenied:
        # Exists but belongs to another user: it cannot be one of our workers.
        return False


def kill_tree(pid: int, create_time: float, *, timeout_s: float = 5.0) -> bool:
    """Kill a process and all its descendants, if it is still the recorded process.

    Children are collected first, so they cannot be re-parented and lost.
    Returns False if the process was already gone (or the PID was reused).
    """
    if not is_alive(pid, create_time):
        return False
    try:
        root = psutil.Process(pid)
        procs = [*root.children(recursive=True), root]
    except psutil.NoSuchProcess:
        return False
    for proc in procs:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=timeout_s)
    return True


def descendants(identity: ProcessIdentity) -> list[ProcessIdentity]:
    """The recorded process's descendants now (empty if it no longer runs), each with its own create time."""
    if not is_alive(identity.pid, identity.create_time):
        return []
    found = []
    try:
        children = psutil.Process(identity.pid).children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return []
    for child in children:
        try:
            found.append(ProcessIdentity(child.pid, child.create_time()))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    return found


def wait_gone(pid: int, create_time: float, *, timeout_s: float, poll_s: float = 0.05) -> bool:
    """True once the recorded process (PID + create time) no longer runs, polling for at most ``timeout_s``.

    The exit-confirmation contract of a termination: on Windows one ``is_alive`` observation right after a kill
    or an exit can still report the process (see ``is_alive``), so an instantaneous "alive" is not proof that the
    kill failed. This returns False only if the process was still observed alive when the bound ran out; a PID
    that now belongs to another process (other create time) counts as gone, so a replacement is never waited on.
    """
    deadline = time.monotonic() + timeout_s
    while True:
        if not is_alive(pid, create_time):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(poll_s, remaining))
