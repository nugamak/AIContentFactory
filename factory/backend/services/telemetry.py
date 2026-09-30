"""Live machine telemetry for the Control Center top bar and dashboard.

Every value is measured; nothing is estimated or invented. A source that is
not available (no NVIDIA driver, access denied) is reported as unavailable
with a reason, never as zero.
"""

from __future__ import annotations

import shutil
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

import psutil

from factory.backend.core.gpu import GpuInfo, query_gpu
from factory.backend.settings import Settings

GPU_CACHE_S = 2.0   # nvidia-smi takes ~50-150 ms on Windows; do not run it on every request


@dataclass
class _GpuCache:
    at: float = 0.0
    info: GpuInfo | None = None


class Telemetry:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._gpu = _GpuCache()
        self._lock = threading.Lock()
        psutil.cpu_percent(interval=None)   # prime: the first call always returns 0.0

    def gpu(self) -> GpuInfo | None:
        with self._lock:
            now = time.monotonic()
            if now - self._gpu.at >= GPU_CACHE_S:
                self._gpu = _GpuCache(now, query_gpu(timeout_s=5.0))
            return self._gpu.info

    def snapshot(self) -> dict[str, Any]:
        mem = psutil.virtual_memory()
        s = self.settings
        disk_path = s.data_dir if s.data_dir.exists() else s.project_root
        disk = shutil.disk_usage(disk_path)
        free_gb = disk.free / 1024**3
        disk_state = "CRITICAL" if free_gb < s.disk_critical_gb else "WARNING" if free_gb < s.disk_warning_gb else "OK"
        gpu = self.gpu()
        return {
            "cpu": {"available": True, "percent": psutil.cpu_percent(interval=None),
                    "cores": psutil.cpu_count(logical=True)},
            "ram": {"available": True, "used_gb": round((mem.total - mem.available) / 1024**3, 2),
                    "total_gb": round(mem.total / 1024**3, 2), "percent": mem.percent},
            "disk": {"available": True, "path": str(disk_path), "free_gb": round(free_gb, 1),
                     "total_gb": round(disk.total / 1024**3, 1), "state": disk_state,
                     "warning_gb": s.disk_warning_gb, "critical_gb": s.disk_critical_gb},
            "gpu": ({"available": True, **asdict(gpu)} if gpu is not None
                    else {"available": False, "reason": "No NVIDIA GPU or nvidia-smi not found"}),
        }
