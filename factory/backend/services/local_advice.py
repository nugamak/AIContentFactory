"""On-demand Daily resource advice. This projection cannot acquire or grant a lease."""

import ctypes
import sys
from dataclasses import dataclass
from datetime import timedelta

import psutil
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError

from factory.backend.ai.registry import ProviderRegistry
from factory.backend.core import comfy_wire, gpu
from factory.backend.core.ids import utcnow
from factory.backend.creative import local_script
from factory.backend.database.models import GpuLockRecord, Job
from factory.backend.jobs.states import ACTIVE, ResourceClass
from factory.backend.services import daily_comfy
from factory.backend.workers.gpu_lock import GpuLockState

MIB = 1024**2


@dataclass(frozen=True)
class DailyProfile:
    instance_id: str
    task: str
    threshold_mib: int | None = None


# Only existing, fixed Daily bindings. A catalog name alone confers no capability.
_PROFILES = ProviderRegistry([
    DailyProfile(local_script.ALIAS, "script"),
    *(DailyProfile(key, "video", daily_comfy.PRESETS[key].gpu_mb)
      for key in (daily_comfy.PROFILE, daily_comfy.DETAIL)),
])


def _occupancy(engine, settings):
    """Match the worker's cooldown and durable ComfyUI phases without touching any owner."""
    try:
        with engine.connect() as conn:
            row = conn.execute(select(GpuLockRecord.state, GpuLockRecord.released_at).where(
                GpuLockRecord.lock_name == settings.gpu_lock_name)).first()
            active = conn.scalar(select(Job.id).where(or_(
                and_(Job.resource_class == ResourceClass.GPU, Job.state.in_(ACTIVE)),
                and_(Job.stage == comfy_wire.STAGE, Job.result["phase"].as_string().in_(comfy_wire.GPU_PHASES)),
            )).limit(1))
    except SQLAlchemyError:
        return "UNKNOWN"
    if active or (row and row.state == GpuLockState.LOCKED):
        return "BUSY"
    if row and row.state != GpuLockState.AVAILABLE:
        if row.state != GpuLockState.RECOVERING or not row.released_at:
            return "UNKNOWN"
        if row.released_at + timedelta(seconds=settings.gpu_cooldown_s) > utcnow():
            return "RECOVERING"
    return "NO_ACTIVE_JOB"


class _PerformanceInfo(ctypes.Structure):
    """Windows PERFORMANCE_INFORMATION. All memory counts except PageSize are in pages."""

    _fields_ = [
        ("cb", ctypes.c_uint32),
        *((key, ctypes.c_size_t) for key in (
            "CommitTotal", "CommitLimit", "CommitPeak", "PhysicalTotal", "PhysicalAvailable",
            "SystemCache", "KernelTotal", "KernelPaged", "KernelNonpaged", "PageSize",
        )),
        ("HandleCount", ctypes.c_uint32),
        ("ProcessCount", ctypes.c_uint32),
        ("ThreadCount", ctypes.c_uint32),
    ]


def _performance_info():
    info = _PerformanceInfo()
    info.cb = ctypes.sizeof(info)
    read = ctypes.WinDLL("psapi.dll", winmode=0x800).GetPerformanceInfo  # System32 only
    read.argtypes = [ctypes.POINTER(_PerformanceInfo), ctypes.c_uint32]
    read.restype = ctypes.c_int
    return info if read(ctypes.byref(info), info.cb) else None


def _commit_sample():
    if sys.platform != "win32":
        return {}
    try:
        info = _performance_info()
    except (OSError, AttributeError):
        info = None
    room = None
    if info and info.PageSize and info.CommitLimit and info.CommitTotal <= info.CommitLimit:
        room = (info.CommitLimit - info.CommitTotal) * info.PageSize // MIB
    return {"windows_commit_available_mib": room}


def _sample(engine, settings):
    try:
        info = gpu.query_device(0, timeout_s=3).info
    except (OSError, OverflowError, ValueError):
        info = None
    checked = utcnow()
    try:
        ram = psutil.virtual_memory().available // MIB
    except (OSError, psutil.Error):
        ram = None
    valid = (info and info.total_mb > 0 and 0 <= info.free_mb <= info.total_mb
             and 0 <= info.used_mb <= info.total_mb)
    margin = max(0, settings.gpu_vram_margin_mb)
    # Free VRAM already reflects other consumers, including resident Ollama models.
    free = min(info.free_mb, info.total_mb - info.used_mb) if valid else None
    return dict(checked_at=checked, device=0, gpu=info.name if valid else None,
                total_mib=info.total_mb if valid else None, free_mib=info.free_mb if valid else None,
                ram_available_mib=ram, margin_mib=margin,
                room_mib=max(0, free - margin) if valid else None,
                occupancy=_occupancy(engine, settings), **_commit_sample())


def _verdict(state, sample, threshold):
    if state in ("MODEL_REQUIRED", "RUNTIME_REQUIRED", "CHANGED", "PORT_REQUIRED"):
        return "NO_FIT", "PROFILE"
    if state == "GPU_DISABLED":
        return "NO_FIT", "GPU_DISABLED"
    if state not in ("FILES_FOUND", "LOCAL_ON_DEMAND", "QUEUE_REACHABLE"):
        return "UNKNOWN", "PROFILE"
    if sample["occupancy"] in ("BUSY", "RECOVERING"):
        return "LIMITED", "OCCUPIED"
    if sample["occupancy"] == "UNKNOWN" or sample["room_mib"] is None:
        return "UNKNOWN", "TELEMETRY"
    if threshold is None:
        # File size and KV are not a measured working set or a queue reservation.
        return "UNKNOWN", "WORKSPACE"
    if threshold + sample["margin_mib"] > sample["total_mib"]:
        return "NO_FIT", "CAPACITY"
    if threshold > sample["room_mib"]:
        return "LIMITED", "FREE_VRAM"
    if state == "QUEUE_REACHABLE":
        return "UNKNOWN", "PROFILE"
    return "FIT", "THRESHOLD_ONLY"


def advise(engine, settings, task, state):
    sample = _sample(engine, settings)
    choices = []
    for key in _PROFILES.ids():
        profile = _PROFILES.get(key)
        if profile.task != task:
            continue
        verdict, reason = _verdict(state, sample, profile.threshold_mib)
        choice = dict(id=key, verdict=verdict, reason=reason, threshold_mib=profile.threshold_mib)
        if task == "script":
            # Qwen GGUF pin qualified in #351. FP16 K + V at the runner's one fixed context.
            kv = 72 * 8 * (128 + 128) * 2 * local_script.CONTEXT_TOKENS
            choice.update(quantization="Q4_K_M", context_tokens=local_script.CONTEXT_TOKENS,
                          weights_bytes=local_script.MODEL_BYTES, kv_estimate_bytes=kv,
                          # #351, same pinned runner. Rounded process peak, never admission.
                          reference_commit_mib=5910, runtime_buffers_bytes=None)
        else:
            preset = daily_comfy.PRESETS[key]
            choice.update(width=preset.width, height=preset.height)
        choices.append(choice)
    return dict(sample=sample, profiles=choices)
