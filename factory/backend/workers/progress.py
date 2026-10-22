"""The progress channel of a long-running ASR job (S1 plan §7.3 "Progress / deadline watchdog", G7).

A job reports progress by atomically replacing ``progress.json`` in its attempt directory
(``data/temp/<job_id>/<token[:8]>/``). The file is the only channel: no table, no migration. The
supervisor-side watchdog reads it; it never trusts it blindly:

* the file carries the identity of the execution that wrote it (job, lease token, worker, PID, create time);
  progress that names any other execution is ignored, as is a missing, oversized or malformed file;
* when no usable progress exists the clock starts at ``jobs.started_at`` (trusted, from the database) and a
  longer start grace applies, so a missing file never causes an instant kill;
* a record with status STARTING is judged against the absolute startup grace from ``jobs.started_at``, never
  against the stall limit; any other status (the first real update) is judged against the stall limit;
* fresh progress never kills before a deadline; a deadline written in the file can only shorten, never
  extend, the absolute cap.

Schema 1 (all times timezone-aware UTC, ISO 8601)::

    {schema, job_id, lease_token, worker_uuid, pid, create_time, stage, status, seq,
     started_at, last_progress_at, deadline_at | null, counters: {str: int|float}}
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from factory.backend.asr.types import as_utc
from factory.backend.core.atomic import write_atomic
from factory.backend.core.ids import utcnow
from factory.backend.settings import Settings

SCHEMA = 1
FILE_NAME = "progress.json"
MAX_BYTES = 16 * 1024
STATUSES = ("STARTING", "RUNNING", "FINISHING")
_KEYS = {"schema", "job_id", "lease_token", "worker_uuid", "pid", "create_time", "stage", "status", "seq",
         "started_at", "last_progress_at", "deadline_at", "counters"}

STALL_LIMIT = "STALL_LIMIT"
DEADLINE = "DEADLINE"
NO_PROGRESS_INFO = "NO_PROGRESS_INFO"
STARTUP_TIMEOUT = "STARTUP_TIMEOUT"          # status STARTING for longer than the absolute startup grace
STARTING = "STARTING"


def attempt_dir(settings: Settings, job_id: str, lease_token: str) -> Path:
    """``data/temp/<job_id>/<token[:8]>``: the directory of exactly one attempt (same rule as prepare)."""
    return settings.temp_dir / job_id / lease_token[:8]


def progress_path(settings: Settings, job_id: str, lease_token: str) -> Path:
    return attempt_dir(settings, job_id, lease_token) / FILE_NAME


@dataclass(frozen=True)
class Execution:
    """Who may write (and whose progress counts): one attempt of one job in one worker process."""

    job_id: str
    lease_token: str
    worker_uuid: str
    pid: int
    create_time: float


@dataclass(frozen=True)
class Progress:
    execution: Execution
    stage: str
    status: str
    seq: int
    started_at: datetime
    last_progress_at: datetime
    deadline_at: datetime | None = None
    counters: Mapping[str, float] = field(default_factory=dict)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def to_document(progress: Progress) -> dict[str, Any]:
    e = progress.execution
    return {"schema": SCHEMA, "job_id": e.job_id, "lease_token": e.lease_token, "worker_uuid": e.worker_uuid,
            "pid": e.pid, "create_time": e.create_time, "stage": progress.stage, "status": progress.status,
            "seq": progress.seq, "started_at": as_utc(progress.started_at).isoformat(),
            "last_progress_at": as_utc(progress.last_progress_at).isoformat(),
            "deadline_at": as_utc(progress.deadline_at).isoformat() if progress.deadline_at else None,
            "counters": dict(progress.counters)}


def parse_document(doc: Any) -> Progress | None:
    """The JSON object -> Progress, or None when it is not exactly a well-formed schema-1 document."""
    if not isinstance(doc, dict) or set(doc) != _KEYS or doc["schema"] != SCHEMA:
        return None
    strings = ("job_id", "lease_token", "worker_uuid", "stage")
    if not all(isinstance(doc[k], str) and doc[k] for k in strings) or doc["status"] not in STATUSES:
        return None
    if not (isinstance(doc["pid"], int) and not isinstance(doc["pid"], bool) and doc["pid"] > 0):
        return None
    if not (_is_number(doc["create_time"]) and doc["create_time"] > 0):
        return None
    if not (isinstance(doc["seq"], int) and not isinstance(doc["seq"], bool) and doc["seq"] >= 0):
        return None
    counters = doc["counters"]
    if not isinstance(counters, dict) or not all(isinstance(k, str) and _is_number(v) for k, v in counters.items()):
        return None
    try:
        started = as_utc(datetime.fromisoformat(str(doc["started_at"])))
        last = as_utc(datetime.fromisoformat(str(doc["last_progress_at"])))
        deadline = as_utc(datetime.fromisoformat(doc["deadline_at"])) if doc["deadline_at"] is not None else None
    except (TypeError, ValueError):                       # unparsable, or naive (rejected by as_utc)
        return None
    execution = Execution(doc["job_id"], doc["lease_token"], doc["worker_uuid"], doc["pid"], float(doc["create_time"]))
    return Progress(execution, doc["stage"], doc["status"], doc["seq"], started, last, deadline, dict(counters))


def read_progress(path: Path) -> Progress | None:
    """The progress at ``path``, or None when the file is missing, too large, unreadable or malformed."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        return parse_document(json.loads(path.read_bytes().decode("utf-8")))
    except (OSError, ValueError):                         # includes UnicodeDecodeError and JSONDecodeError
        return None


class ProgressWriter:
    """Written by the job. ``update`` replaces the file atomically; ``seq`` increases on every call."""

    def __init__(self, path: Path, execution: Execution, stage: str, *,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.path, self.execution, self.stage, self._clock = path, execution, stage, clock
        self._started = as_utc(clock())
        self._seq = 0

    def update(self, *, status: str = "RUNNING", deadline_in_s: float | None = None,
               counters: Mapping[str, float] | None = None) -> Progress:
        if status not in STATUSES:
            raise ValueError(f"unknown progress status {status!r}")
        now = as_utc(self._clock())
        deadline = now + timedelta(seconds=deadline_in_s) if deadline_in_s is not None else None
        progress = Progress(self.execution, self.stage, status, self._seq, self._started, now, deadline,
                            dict(counters or {}))
        self._seq += 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(to_document(progress), sort_keys=True, allow_nan=False).encode("utf-8")
        write_atomic(self.path, data)
        return progress


@dataclass(frozen=True)
class Verdict:
    stalled: bool
    reason: str | None                    # STALL_LIMIT | DEADLINE | NO_PROGRESS_INFO | STARTUP_TIMEOUT when stalled
    basis: str                            # PROGRESS | JOB_START
    last_progress_at: datetime | None


def judge(progress: Progress | None, expected: Execution, *, job_started_at: datetime | None, now: datetime,
          stall_s: float, startup_grace_s: float, deadline_cap_s: float) -> Verdict:
    """Is the execution ``expected`` stalled? Conservative: when in doubt, not stalled.

    ``job_started_at`` is ``jobs.started_at`` (the database, not the file)."""
    now = as_utc(now)
    started = as_utc(job_started_at) if job_started_at is not None else None
    cap_at = started + timedelta(seconds=deadline_cap_s) if started is not None else None
    usable = progress if progress is not None and progress.execution == expected else None
    if usable is not None:
        last = min(usable.last_progress_at, now)          # a time from the future counts as "now", never as stale
        deadline = min(usable.deadline_at, cap_at) if usable.deadline_at and cap_at else (usable.deadline_at or cap_at)
        if deadline is not None and now >= deadline:
            return Verdict(True, DEADLINE, "PROGRESS", last)
        if usable.status == STARTING:
            # Still in the startup phase (an explicit state written by the job, not inferred from timing): the
            # absolute startup grace, counted from the trusted database start, applies. Repeated STARTING writes
            # cannot extend it, and a STARTING record never makes the watchdog stricter than a missing file.
            if started is not None and (now - started).total_seconds() >= startup_grace_s:
                return Verdict(True, STARTUP_TIMEOUT, "PROGRESS", last)
            return Verdict(False, None, "PROGRESS", last)
        if (now - last).total_seconds() >= stall_s:
            return Verdict(True, STALL_LIMIT, "PROGRESS", last)
        return Verdict(False, None, "PROGRESS", last)
    if started is None:
        return Verdict(False, None, "JOB_START", None)    # nothing trustworthy to measure from
    if cap_at is not None and now >= cap_at:
        return Verdict(True, DEADLINE, "JOB_START", started)
    if (now - started).total_seconds() >= startup_grace_s:
        return Verdict(True, NO_PROGRESS_INFO, "JOB_START", started)
    return Verdict(False, None, "JOB_START", started)
