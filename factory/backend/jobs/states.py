"""Job states and the table of allowed transitions (spec §89, report section Q).

A transition that is not in the table raises InvalidTransition; the queue
never writes an unexpected state silently.
"""

from __future__ import annotations

from enum import StrEnum


class JobState(StrEnum):
    QUEUED = "QUEUED"
    LEASED = "LEASED"
    RUNNING = "RUNNING"
    WAITING_RESOURCE = "WAITING_RESOURCE"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    WAITING_QUOTA = "WAITING_QUOTA"
    PUBLISH_STATUS_UNKNOWN = "PUBLISH_STATUS_UNKNOWN"
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    DEAD_LETTER = "DEAD_LETTER"


class ResourceClass(StrEnum):
    """Which worker kind runs a job (report section C)."""

    CPU = "CPU"
    GPU = "GPU"
    NET = "NET"
    PUB = "PUB"
    AI = "AI"


class ErrorClass(StrEnum):
    TRANSIENT = "TRANSIENT"   # network, timeout, SQLITE_BUSY, 5xx: retried
    PERMANENT = "PERMANENT"   # broken file, 4xx, validation: not retried


S = JobState

# States a worker may lease from once next_attempt_at has passed.
LEASABLE: frozenset[JobState] = frozenset({S.QUEUED, S.RETRY_SCHEDULED, S.WAITING_RESOURCE})

# States that hold a lease; a lease that expires in one of them is reclaimed.
ACTIVE: frozenset[JobState] = frozenset({S.LEASED, S.RUNNING})

TERMINAL: frozenset[JobState] = frozenset({S.COMPLETED, S.FAILED, S.CANCELLED})

ALLOWED: dict[JobState, frozenset[JobState]] = {
    S.QUEUED: frozenset({S.LEASED, S.CANCELLED}),
    S.RETRY_SCHEDULED: frozenset({S.LEASED, S.CANCELLED}),
    S.WAITING_RESOURCE: frozenset({S.LEASED, S.CANCELLED}),
    S.LEASED: frozenset({
        S.RUNNING,
        S.WAITING_RESOURCE,   # the worker could not get the GPU / RAM it needs
        S.RETRY_SCHEDULED,    # lease reclaimed or released before work started
        S.DEAD_LETTER,
        S.CANCELLED,
    }),
    S.RUNNING: frozenset({
        S.COMPLETED,
        S.FAILED,
        S.RETRY_SCHEDULED,
        S.DEAD_LETTER,
        S.WAITING_RESOURCE,
        S.WAITING_APPROVAL,
        S.WAITING_QUOTA,
        S.PUBLISH_STATUS_UNKNOWN,
        S.CANCELLED,
    }),
    # Released by a person (REVIEW) or by the quota window; back to the queue.
    S.WAITING_APPROVAL: frozenset({S.QUEUED, S.CANCELLED}),
    S.WAITING_QUOTA: frozenset({S.QUEUED, S.CANCELLED}),
    # Only publication reconciliation may resolve it (report section AC); never auto-retried.
    S.PUBLISH_STATUS_UNKNOWN: frozenset({S.COMPLETED, S.FAILED, S.QUEUED}),
    # UI actions RETRY / RESUME re-queue it; DISCARD cancels (spec §93).
    S.DEAD_LETTER: frozenset({S.QUEUED, S.CANCELLED}),
    S.FAILED: frozenset({S.QUEUED}),
    S.COMPLETED: frozenset(),
    S.CANCELLED: frozenset(),
}


class InvalidTransition(Exception):
    def __init__(self, current: JobState | str, target: JobState | str) -> None:
        super().__init__(f"job state transition {current} -> {target} is not allowed")
        self.current = current
        self.target = target


def check_transition(current: JobState | str, target: JobState | str) -> None:
    if JobState(target) not in ALLOWED[JobState(current)]:
        raise InvalidTransition(current, target)
