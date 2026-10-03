from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil

from factory.backend.core.process import is_alive


def wait_for(predicate: Callable[[], Any], timeout: float = 30.0, interval: float = 0.05, what: str = "") -> Any:
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out after {timeout}s waiting for {what or predicate}")
        time.sleep(interval)


def wait_until_dead(pid: int, create_time: float, *, timeout: float = 10.0, what: str = "") -> None:
    """Wait, bounded, until is_alive() reports an exited process as dead.

    Windows may still list a PID for a moment after the process has exited
    (psutil's own Process.wait() polls for this), so is_alive() right after
    kill() and wait() can briefly say True.
    """
    wait_for(lambda: not is_alive(pid, create_time), timeout=timeout, what=what or f"PID {pid} seen as dead")


def read_marker(temp_dir: Path, job_id: str) -> dict[str, Any] | None:
    path = temp_dir / job_id / "marker.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def pid_gone(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def hard_kill(pid: int) -> None:
    try:
        psutil.Process(pid).kill()
    except psutil.NoSuchProcess:
        pass
