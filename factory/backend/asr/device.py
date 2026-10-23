"""Device and profile selection (S1 plan §5.5, G11). Pure logic; no CUDA, no ctranslate2 import.

* ``pin_at_finalize``: the device is GPU when the GPU is enabled and the worker-side probe record is ok and
  fresh, otherwise CPU. The API never imports ctranslate2: it only reads the probe record that a probe
  process (G11, S1.2b) wrote to ``system_state["asr.gpu_probe"]``.
* ``fit_gpu_profile``: the first profile of a fallback chain whose estimated VRAM fits the free VRAM.
* ``admit_gpu`` (S1.2c-B): what a GPU-pinned transcription does with the GPU lock's outcome, before any model loads
  (DECISIONS S1.2c-B-ADMISSION).
* ``gpu_taint`` (S1.2c-B): whether an earlier attempt of the same job leaves its GPU work's outcome unknown, so this
  attempt must not touch the GPU (DECISIONS S1.2c-B-TAINT).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from factory.backend.asr.backend import cpu_profile_of
from factory.backend.asr.config import AsrConfig, Profile
from factory.backend.asr.types import as_utc

PROBE_STATE_KEY = "asr.gpu_probe"


@dataclass(frozen=True)
class GpuProbe:
    ok: bool
    error_code: str | None
    checked_at: datetime
    ctranslate2_version: str | None = None
    driver_version: str | None = None


def parse_probe(value: Any) -> GpuProbe | None:
    """The ``system_state`` JSON -> a probe, or None when it is missing or malformed (then: CPU)."""
    if not isinstance(value, dict) or not isinstance(value.get("ok"), bool):
        return None
    try:
        at = as_utc(datetime.fromisoformat(str(value["checked_at"])))
    except (KeyError, ValueError):                              # missing, unparsable or naive: no probe (CPU)
        return None
    return GpuProbe(value["ok"], value.get("error_code"), at, value.get("ctranslate2_version"),
                    value.get("driver_version"))


def probe_usable(probe: GpuProbe | None, now: datetime, ttl_s: float) -> bool:
    """Fresh and ok. ``now`` must be timezone-aware (a naive one raises ValueError); equivalent instants in any
    offset give the same answer."""
    now = as_utc(now)
    if probe is None or not probe.ok:
        return False
    age = now - as_utc(probe.checked_at)
    return timedelta(0) <= age <= timedelta(seconds=ttl_s)


def pin_at_finalize(config: AsrConfig, *, gpu_enabled: bool, probe: GpuProbe | None,
                    now: datetime) -> tuple[str, Profile]:
    """The requested profile of a new run (plan §5.5)."""
    name = config.defaults.gpu if gpu_enabled and probe_usable(probe, now, config.limits.gpu_probe_ttl_s) \
        else config.defaults.cpu
    return name, config.profile(name)


def fit_gpu_profile(config: AsrConfig, start: str, *, free_vram_mb: int | None, margin_mb: int) -> str | None:
    """Walk the fallback chain from ``start`` and return the first GPU profile that fits, else None (use CPU).
    Unknown free VRAM does not veto the start profile; the GPU lock's own VRAM wait still applies."""
    current: str | None = start
    while current is not None:
        profile = config.profile(current)
        if profile.device == "GPU" and (free_vram_mb is None or (profile.est_vram_mb or 0) + margin_mb <= free_vram_mb):
            return current
        current = profile.fallback
    return None


# -- S1.2c-B: admission of a GPU model and the previous-outcome taint ----------------------------------------------

# The GPU lock's outcome codes (workers.gpu_lock: ACQUIRED / BUSY / RECOVERING / VRAM_LOW), as admission reads them.
LOCK_ACQUIRED, LOCK_BUSY, LOCK_RECOVERING, LOCK_VRAM_LOW = "ACQUIRED", "BUSY", "RECOVERING", "VRAM_LOW"


class Admit(StrEnum):
    LOAD = "LOAD"        # load the pinned profile's model, once, while the lock is held
    REPIN = "REPIN"      # no model here: fenced restart on ``profile`` under a fresh generation
    DEFER = "DEFER"      # no model here: back to WAITING_RESOURCE without an attempt


@dataclass(frozen=True)
class Admission:
    action: Admit
    profile: str | None = None           # LOAD: the pinned profile; REPIN: the target profile
    reason: str = ""                     # REPIN: the restart reason; DEFER: why it waits


def admit_gpu(config: AsrConfig, profile: str, *, lock: str, free_vram_mb: int | None,
              margin_mb: int) -> Admission:
    """The admission decision for a GPU-pinned transcription (DECISIONS S1.2c-B-ADMISSION). Pure.

    BUSY / RECOVERING -> DEFER. Without a free-VRAM figure -> DEFER (VRAM_UNKNOWN): a model is never loaded on faith,
    because an over-subscribed GPU slows down instead of failing (S1.2c-SYSMEM). With a figure that covers the pinned
    profile's estimate + margin (lock ACQUIRED) -> LOAD. Otherwise -> REPIN to the first GPU profile of the fallback
    chain that fits, else to the chain's CPU profile (reason GPU_VRAM_LOW); a chain with neither -> DEFER."""
    pinned = config.profile(profile)
    if pinned.device != "GPU":
        raise ValueError(f"{profile} is not a GPU profile")
    if lock not in (LOCK_ACQUIRED, LOCK_BUSY, LOCK_RECOVERING, LOCK_VRAM_LOW):
        raise ValueError(f"unknown GPU lock outcome {lock!r}")
    if lock == LOCK_BUSY:
        return Admission(Admit.DEFER, reason="GPU_BUSY")
    if lock == LOCK_RECOVERING:
        return Admission(Admit.DEFER, reason="GPU_RECOVERING")
    if free_vram_mb is None:
        return Admission(Admit.DEFER, reason="VRAM_UNKNOWN")
    if lock == LOCK_ACQUIRED and (pinned.est_vram_mb or 0) + margin_mb <= free_vram_mb:
        return Admission(Admit.LOAD, profile)
    target = fit_gpu_profile(config, pinned.fallback, free_vram_mb=free_vram_mb, margin_mb=margin_mb) \
        if pinned.fallback is not None else None
    if target is None:
        target = cpu_profile_of(config, profile)
    if target is None:
        return Admission(Admit.DEFER, reason="VRAM_LOW")
    return Admission(Admit.REPIN, target, "GPU_VRAM_LOW")


# The previous attempt's durable outcome marker (the first token of jobs.last_error) -> the re-pin reason. Only these
# two leave the outcome of the GPU work unknown: the watchdog killed a stalled native call, or the worker was lost.
# A deferral, a factory stop (release_owned_by: stop is not a crash) and a known non-GPU retry (DISK_FULL, a locked
# output) carry no marker and taint nothing; a caught GPU error never retries, the handler re-pins at once.
GPU_TAINT = {"ASR_STALLED": "GPU_ATTEMPT_STALLED", "WORKER_STOPPED": "GPU_ATTEMPT_LOST"}


def gpu_taint(previous_marker: str | None) -> str | None:
    """The re-pin reason when this GPU attempt must not touch the GPU, else None (DECISIONS S1.2c-B-TAINT)."""
    return GPU_TAINT.get(previous_marker) if previous_marker else None
