"""Diagnostic stages for self-tests and fault injection (report section AK).

They touch nothing outside data/temp/<job_id>/ and accept only numbers and
enum values from the payload, never paths or commands.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from factory.backend.core.atomic import write_atomic
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import register

MARKER = "marker.json"
MAX_SECONDS = 3600.0


def _seconds(ctx: JobContext, default: float = 0.0) -> float:
    value = float(ctx.payload.get("seconds", default))
    return min(max(value, 0.0), MAX_SECONDS)


def _marker(ctx: JobContext, **extra: Any) -> None:
    data = {"job_id": ctx.lease.job_id, "pid": ctx.identity.pid, "create_time": ctx.identity.create_time,
            "attempt": ctx.lease.attempt, **extra}
    write_atomic(ctx.temp_dir / MARKER, json.dumps(data).encode("utf-8"))


@register("diag.noop")
def noop(ctx: JobContext) -> dict[str, Any]:
    return {"ok": True, "pid": ctx.identity.pid, "attempt": ctx.lease.attempt}


@register("diag.sleep")
def sleep(ctx: JobContext) -> dict[str, Any]:
    _marker(ctx)
    ctx.wait(_seconds(ctx, 1.0))
    return {"ok": True, "pid": ctx.identity.pid, "attempt": ctx.lease.attempt}


@register("diag.fail")
def fail(ctx: JobContext) -> None:
    if ctx.payload.get("error_class") == "TRANSIENT":
        raise TransientJobError("diagnostic transient failure")
    raise PermanentJobError("diagnostic permanent failure")


@register("diag.spawn_child")
def spawn_child(ctx: JobContext) -> dict[str, Any]:
    """Start a long-running grandchild (stands in for ffmpeg.exe) and wait."""
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(600)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        _marker(ctx, child_pid=child.pid)
        ctx.wait(_seconds(ctx, 600.0))
    finally:
        child.kill()
        child.wait()
    return {"ok": True}


@register("diag.gpu_hold")
def gpu_hold(ctx: JobContext) -> dict[str, Any]:
    with ctx.gpu(timeout_s=float(ctx.payload.get("lock_timeout_s", 1.0))):
        _marker(ctx, gpu=True)
        ctx.wait(_seconds(ctx, 1.0))
    return {"ok": True, "pid": os.getpid()}
