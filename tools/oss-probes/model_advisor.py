"""Read-only, single-slot GGUF capacity probe. No detection, lease acquisition or dispatch."""
from __future__ import annotations

from dataclasses import dataclass

from factory.backend.ai.providers import FUTURE_LOCAL_PROVIDERS
from factory.backend.ai.registry import ProviderRegistry
from factory.backend.ai.roles import CatalogEntry
from factory.backend.core.gpu import DeviceQuery
from factory.backend.workers.gpu_lock import ACQUIRED, BUSY, RECOVERING, VRAM_LOW

MIB = 1 << 20
LOCAL_IDS = frozenset(row["id"] for row in FUTURE_LOCAL_PROVIDERS)


@dataclass(frozen=True)
class LocalProfile:
    """Trusted, local-only binding for a single artifact and a fixed-context backend."""
    entry: CatalogEntry
    weights_bytes: int | None
    kv_bytes_per_token: int | None
    kv_fixed_bytes: int | None
    runtime_tokens: int | None
    gpu_overhead_bytes: int | None
    host_required_bytes: int | None
    backend_compatible: bool | None  # includes the selected driver
    verified_artifact: bool | None


@dataclass(frozen=True)
class Snapshot:
    """One observation. Devices in ordinal order. Caps are net of manager reservations."""
    devices: tuple[DeviceQuery, ...]
    available_ram_bytes: int | None
    gpu_cap_bytes: int | None
    ram_cap_bytes: int | None
    margin_mb: int
    lease_code: str | None
    job_est_vram_mb: int | None = None  # optional queue profile floor before margin
    ollama_resident_bytes: int | None = None  # already reflected in free memory


def _valid(value, minimum=0):
    return type(value) is int and value >= minimum


def advise(registry: ProviderRegistry, profile: LocalProfile, snapshot: Snapshot,
           *, task: str, tokens: int) -> dict:
    """Capacity under this profile only. The caller must refresh every input before actual admission."""
    if task not in {"script", "analysis", "vision"} or not _valid(tokens, 1):
        raise ValueError("Invalid task or total context")
    p, s = profile, snapshot
    entry = p.entry
    device = s.devices[0] if s.devices else DeviceQuery(None)
    gpu = device.info if device.present is True else None
    known = all(_valid(v, 1) for v in (p.runtime_tokens, entry.context_tokens))
    limit = min(p.runtime_tokens, entry.context_tokens) if known else None
    kv = None
    if _valid(p.kv_bytes_per_token, 1) and _valid(p.kv_fixed_bytes) and _valid(p.runtime_tokens, 1):
        kv = p.kv_bytes_per_token * p.runtime_tokens + p.kv_fixed_bytes
    subtotal = p.weights_bytes + kv if _valid(p.weights_bytes, 1) and kv is not None else None
    estimate = subtotal + p.gpu_overhead_bytes if subtotal is not None and _valid(p.gpu_overhead_bytes) else None

    if estimate is not None and s.job_est_vram_mb is not None:
        estimate = max(estimate, s.job_est_vram_mb * MIB) if _valid(s.job_est_vram_mb) else None

    room = ram = None
    if (gpu and _valid(gpu.total_mb, 1) and _valid(gpu.free_mb) and _valid(gpu.used_mb)
            and max(gpu.free_mb, gpu.used_mb) <= gpu.total_mb
            and _valid(s.gpu_cap_bytes) and _valid(s.margin_mb)):
        free = min(gpu.free_mb, gpu.total_mb - gpu.used_mb)
        room = min(s.gpu_cap_bytes, max(0, free - s.margin_mb) * MIB)
    if _valid(s.available_ram_bytes) and _valid(s.ram_cap_bytes):
        ram = min(s.available_ram_bytes, s.ram_cap_bytes)

    notes = []
    if subtotal is not None and room is not None and subtotal > room:
        notes.append("SUBTOTAL_ABOVE_BUDGET")
    if len(s.devices) > 1:
        notes.append("GPU0_ONLY")
    if _valid(s.ollama_resident_bytes, 1):
        notes.append("RESIDENT_NOT_RECLAIMED")
    answer = {
        "schema": "oss.local-fit/1", "model": entry.ref.public(), "task": task,
        "requested_tokens": tokens, "context_limit": limit, "allocated_tokens": p.runtime_tokens,
        "observed": {"free_gpu_mib": gpu.free_mb if gpu else None, "free_ram_bytes": s.available_ram_bytes,
                     "resident_bytes": s.ollama_resident_bytes, "lease_code": s.lease_code},
        "profile": {"weights_bytes": p.weights_bytes, "gpu_overhead_bytes": p.gpu_overhead_bytes,
                    "job_est_vram_mib": s.job_est_vram_mb},
        "budget": {"gpu_bytes": room, "ram_bytes": ram},
        "estimated": {"weights_plus_kv_bytes": subtotal, "kv_bytes": kv,
                      "gpu_bytes": estimate, "ram_bytes": p.host_required_bytes},
        "notes": notes, "can_start": False,
    }

    def result(status, reasons, alternative):
        return {**answer, "status": status, "reasons": reasons, "alternative": alternative}

    if (entry.ref.provider_id not in LOCAL_IDS or entry.ref.provider_id not in registry.ids()
            or entry.status != "active"):
        return result("UNKNOWN", ["NO_ACTIVE_BINDING"], "CHECK_PROVIDER")
    if p.verified_artifact is False:
        return result("NO_FIT", ["ARTIFACT_MISMATCH"], "VERIFY_FILES")
    if device.present is False or p.backend_compatible is False:
        return result("NO_FIT", ["GPU_ABSENT" if device.present is False else "BACKEND_INCOMPATIBLE"],
                      "CHECK_LOCAL_PROFILE")
    if (any(_valid(cap, 1) and tokens > cap for cap in (p.runtime_tokens, entry.context_tokens))
            or (known and p.runtime_tokens > entry.context_tokens)):
        return result("NO_FIT", ["CONTEXT_LIMIT"], "CHECK_CONTEXT")
    missing = []
    if p.verified_artifact is not True:
        missing.append("ARTIFACT_UNVERIFIED")
    if (("vision" if task == "vision" else "text") not in entry.capabilities
            or (task == "script" and entry.structured_output is not True)):
        missing.append("CAPABILITY_UNCONFIRMED")
    if not known:
        missing.append("CONTEXT_UNKNOWN")
    if not gpu or not (gpu.driver or "").strip() or p.backend_compatible is not True:
        missing.append("BACKEND_UNVERIFIED")
    if room is None or ram is None or (s.job_est_vram_mb is not None and not _valid(s.job_est_vram_mb)):
        missing.append("BUDGET_UNKNOWN")
    if not _valid(p.weights_bytes, 1):
        missing.append("WEIGHTS_UNKNOWN")
    if kv is None:
        missing.append("KV_UNKNOWN")
    if not _valid(p.gpu_overhead_bytes) or not _valid(p.host_required_bytes, 1):
        missing.append("WORKSPACE_UNKNOWN")
    if s.lease_code not in (ACQUIRED, BUSY, RECOVERING, VRAM_LOW):
        missing.append("LEASE_UNKNOWN")
    if missing:
        return result("UNKNOWN", missing, "CHECK_PROFILE")
    if estimate > max(0, gpu.total_mb - s.margin_mb) * MIB:
        return result("NO_FIT", ["GPU_CAPACITY"], "SMALLER_LOCAL_PROFILE")
    limited = []
    if s.lease_code != ACQUIRED:
        limited.append(s.lease_code)
    if estimate > room:
        limited.append("GPU_BUDGET")
    if p.host_required_bytes > ram:
        limited.append("RAM_BUDGET")
    if limited:
        return result("LIMITED", limited, "RECHECK_RESOURCES")
    return result("FIT", ["MEMORY_ESTIMATE_ONLY"], "RECHECK_AT_DISPATCH")
