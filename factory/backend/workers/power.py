"""Windows sleep prevention while a heavy job executes (S1 plan §7.3 "Windows sleep prevention", R6-6).

``SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`` is a per-thread request, so the job runs, and
the request is made and cleared, on the same thread. It is cleared with ``ES_CONTINUOUS`` alone in a ``finally``.
No power plan or system setting is changed. Failing to set it never fails the job: the job is more important
than the nap. Other platforms get the no-op guard. Tests use a recording guard; no test changes a real power
state.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

from factory.backend.core.logging import get_logger

log = get_logger(__name__)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class SleepGuard(Protocol):
    def prevent(self) -> bool:
        """Ask the system not to sleep. True if the request was accepted."""

    def restore(self) -> bool:
        """Withdraw the request. True if it was accepted."""


class NullGuard:
    """Non-Windows platforms (and a disabled guard): nothing to do."""

    def prevent(self) -> bool:
        return False

    def restore(self) -> bool:
        return False


class WindowsSleepGuard:
    def __init__(self) -> None:
        import ctypes

        self._set = ctypes.windll.kernel32.SetThreadExecutionState        # type: ignore[attr-defined]
        self._set.restype = ctypes.c_uint32
        self._set.argtypes = [ctypes.c_uint32]

    def prevent(self) -> bool:
        return bool(self._set(ES_CONTINUOUS | ES_SYSTEM_REQUIRED))

    def restore(self) -> bool:
        return bool(self._set(ES_CONTINUOUS))


def default_guard() -> SleepGuard:
    if sys.platform != "win32":
        return NullGuard()
    try:
        return WindowsSleepGuard()
    except Exception as exc:  # noqa: BLE001 - never block the worker over sleep prevention
        log.warning("power.guard_unavailable", error=type(exc).__name__)
        return NullGuard()


@contextmanager
def prevent_sleep(guard: SleepGuard) -> Iterator[bool]:
    """Hold the request for the block. Yields whether it was accepted; neither the request nor the restore
    can raise out of here."""
    held = False
    try:
        held = bool(guard.prevent())
    except Exception as exc:  # noqa: BLE001
        log.warning("power.prevent_failed", error=type(exc).__name__)
    try:
        yield held
    finally:
        try:
            guard.restore()
        except Exception as exc:  # noqa: BLE001
            log.warning("power.restore_failed", error=type(exc).__name__)
