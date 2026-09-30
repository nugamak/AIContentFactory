"""Process identity that survives PID reuse (spec §52, report section U).

Windows reuses PIDs quickly, so a PID alone does not say that the process we
recorded is still running. A process is the same one only if its PID exists
and its creation time matches the recorded one within a tolerance.
"""

from __future__ import annotations

import os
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
