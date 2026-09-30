"""NVIDIA GPU queries through nvidia-smi (no CUDA libraries needed)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_WINDOWS_SMI = Path(r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe")


@dataclass(frozen=True)
class GpuInfo:
    name: str
    driver: str
    total_mb: int
    used_mb: int
    free_mb: int
    utilization_pct: int | None = None


def find_nvidia_smi() -> str | None:
    smi = shutil.which("nvidia-smi")
    if smi is None and sys.platform == "win32" and _WINDOWS_SMI.is_file():
        smi = str(_WINDOWS_SMI)
    return smi


def query_gpu(index: int = 0, *, timeout_s: float = 20.0) -> GpuInfo | None:
    """Current state of GPU ``index``, or None if there is no NVIDIA GPU / driver."""
    smi = find_nvidia_smi()
    if smi is None:
        return None
    try:
        proc = subprocess.run(
            [smi, f"--id={index}", "--query-gpu=name,driver_version,memory.total,memory.used,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, timeout=timeout_s, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = proc.stdout.decode("utf-8", errors="replace").strip().splitlines()
    if proc.returncode != 0 or not lines:
        return None
    parts = [p.strip() for p in lines[0].split(",")]
    if len(parts) < 5:
        return None
    try:
        total, used, free = (int(float(v)) for v in parts[2:5])
    except ValueError:
        return None
    utilization: int | None = None
    if len(parts) > 5:
        try:
            utilization = int(float(parts[5]))
        except ValueError:   # "[N/A]" on some laptop GPUs
            utilization = None
    return GpuInfo(parts[0], parts[1], total, used, free, utilization)
