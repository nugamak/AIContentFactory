"""Which stages get the ASR runtime protections of S1.2b, and the machine-readable outcome markers.

The set is data, not a handler registry: naming a stage here registers nothing. S1.2b adds no ASR handler
(DECISIONS S1-DEFERRED-ACTIVATION); the protections apply the moment one is registered under such a name.

* ``ONE_SHOT_STAGES``: the worker process exits after one job of the stage (native ASR libraries keep
  memory and, on the GPU, VRAM; the OS frees it with the process; plan §7.3 "CPU-ASR mode").
* ``WATCHED_STAGES``: the progress / deadline watchdog (G7) and the sleep prevention (R6-6) apply.

Markers are the first token of ``jobs.last_error`` (``CODE: detail``); ``pipeline.transition.reconcile_serial``
reads them before the generic ``STAGE_*`` code (plan §5.5, §7.3).
"""

from __future__ import annotations

from collections.abc import Mapping

ASR_STAGES: frozenset[str] = frozenset({"s1.transcribe"})
ONE_SHOT_STAGES: frozenset[str] = ASR_STAGES
WATCHED_STAGES: frozenset[str] = ASR_STAGES

WORKER_STOPPED = "WORKER_STOPPED"
GPU_DISABLED = "GPU_DISABLED"
ASR_STALLED = "ASR_STALLED"
OUTCOME_MARKERS: frozenset[str] = frozenset({WORKER_STOPPED, GPU_DISABLED, ASR_STALLED})


def marker(code: str, detail: str) -> str:
    """``CODE: detail`` for ``jobs.last_error``."""
    if code not in OUTCOME_MARKERS:
        raise ValueError(f"not an outcome marker: {code!r}")
    return f"{code}: {detail}"


def worker_stopped_prefixes() -> Mapping[str, str]:
    """For ``JobQueue.reclaim_*``: the reason prefix of a job of a watched stage whose worker is gone."""
    return {stage: f"{WORKER_STOPPED}: " for stage in WATCHED_STAGES}
