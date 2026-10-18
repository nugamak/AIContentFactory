"""Device and profile selection (S1 plan §5.5, G11). Pure logic; no CUDA, no ctranslate2 import.

* ``pin_at_finalize``: the device is GPU when the GPU is enabled and the worker-side probe record is ok and
  fresh, otherwise CPU. The API never imports ctranslate2: it only reads the probe record that a probe
  process (G11, S1.2b) wrote to ``system_state["asr.gpu_probe"]``.
* ``fit_gpu_profile``: the first profile of a fallback chain whose estimated VRAM fits the free VRAM.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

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
