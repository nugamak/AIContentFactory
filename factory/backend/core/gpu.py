"""NVIDIA GPU queries through nvidia-smi (no CUDA libraries needed)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_WINDOWS_SMI = (
    Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe",   # DCH drivers
    Path(r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"),
)
NO_DEVICE_EXIT = 6            # nvidia-smi: "No devices were found" (checked on the laptop, driver 616.92)


@dataclass(frozen=True)
class GpuInfo:
    name: str
    driver: str
    total_mb: int
    used_mb: int
    free_mb: int
    utilization_pct: int | None = None


@dataclass(frozen=True)
class DeviceQuery:
    """What nvidia-smi says about one GPU. ``present`` is True (with ``info``), False for an explicit "no" (no
    NVIDIA driver tool installed, or nvidia-smi answered "No devices were found") and None when it could not
    tell (it did not start or finish, failed otherwise, or gave an unreadable answer)."""

    present: bool | None
    info: GpuInfo | None = None


def find_nvidia_smi() -> str | None:
    smi = shutil.which("nvidia-smi")
    if smi is None and sys.platform == "win32":
        smi = next((str(p) for p in _WINDOWS_SMI if p.is_file()), None)
    return smi


def query_device(index: int = 0, *, timeout_s: float = 20.0) -> DeviceQuery:
    """Ask nvidia-smi about GPU ``index``, telling "no such GPU" apart from "no answer"."""
    smi = find_nvidia_smi()
    if smi is None:
        return DeviceQuery(False)
    try:
        proc = subprocess.run(
            [smi, f"--id={index}", "--query-gpu=name,driver_version,memory.total,memory.used,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, timeout=timeout_s, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return DeviceQuery(None)
    if proc.returncode == NO_DEVICE_EXIT:
        return DeviceQuery(False)
    lines = proc.stdout.decode("utf-8", errors="replace").strip().splitlines()
    if proc.returncode != 0 or not lines:
        return DeviceQuery(None)
    parts = [p.strip() for p in lines[0].split(",")]
    if len(parts) < 5:
        return DeviceQuery(None)
    try:
        total, used, free = (int(float(v)) for v in parts[2:5])
    except ValueError:
        return DeviceQuery(None)
    utilization: int | None = None
    if len(parts) > 5:
        try:
            utilization = int(float(parts[5]))
        except ValueError:   # "[N/A]" on some laptop GPUs
            utilization = None
    return DeviceQuery(True, GpuInfo(parts[0], parts[1], total, used, free, utilization))


def query_gpu(index: int = 0, *, timeout_s: float = 20.0) -> GpuInfo | None:
    """Current state of GPU ``index``, or None if there is no NVIDIA GPU / driver (or nvidia-smi cannot tell)."""
    return query_device(index, timeout_s=timeout_s).info
