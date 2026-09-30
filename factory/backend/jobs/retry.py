"""Retry engine (spec §92–93): error classes, backoff with full jitter."""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from sqlalchemy.exc import OperationalError

from factory.backend.jobs.states import ErrorClass


class JobError(Exception):
    """Raise from a job handler to state the error class explicitly."""

    error_class = ErrorClass.PERMANENT


class TransientJobError(JobError):
    error_class = ErrorClass.TRANSIENT


class PermanentJobError(JobError):
    error_class = ErrorClass.PERMANENT


_TRANSIENT_TYPES: tuple[type[BaseException], ...] = (
    TimeoutError,
    ConnectionError,   # includes ConnectionResetError, BrokenPipeError
)


def _is_sqlite_busy(exc: BaseException) -> bool:
    if isinstance(exc, OperationalError):
        exc = exc.orig or exc
    if isinstance(exc, sqlite3.OperationalError):
        message = str(exc).lower()
        return "locked" in message or "busy" in message
    return False


def classify(exc: BaseException) -> ErrorClass:
    """Unknown errors are PERMANENT: blindly retrying them wastes work (spec §92)."""
    if isinstance(exc, JobError):
        return exc.error_class
    if isinstance(exc, _TRANSIENT_TYPES) or _is_sqlite_busy(exc):
        return ErrorClass.TRANSIENT
    return ErrorClass.PERMANENT


def backoff_delay(
    attempt: int,
    *,
    base_s: float = 5.0,
    cap_s: float = 600.0,
    rng: random.Random | None = None,
) -> timedelta:
    """Exponential backoff with full jitter: uniform(0, min(cap, base * 2**(attempt-1))).

    ``attempt`` is the number of the attempt that just failed, starting at 1.
    """
    if attempt < 1:
        raise ValueError("attempt starts at 1")
    ceiling = min(cap_s, base_s * 2 ** (attempt - 1))
    return timedelta(seconds=(rng or random).uniform(0.0, ceiling))
