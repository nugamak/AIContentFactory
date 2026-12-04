"""Open the existing X pilot in the signed-in Windows operator's own console."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
from pathlib import Path

from factory.backend.review.service import ReviewError
from factory.backend.settings import Settings

_lock = threading.Lock()
_window: subprocess.Popen | None = None


def available() -> bool:
    if os.name != "nt" or Path(sys.executable).name.lower() not in {"python.exe", "python3.exe"}:
        return False
    session = ctypes.c_uint()
    return bool(ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
                and session.value and not ctypes.windll.shell32.IsUserAnAdmin())


def launch(settings: Settings, slug: str, receipt: dict) -> None:
    global _window
    if not available():
        raise ReviewError("X_DESKTOP_UNAVAILABLE", "Open Factory in a standard Windows desktop session.", 409)
    if receipt["state"] != "QUEUED" or receipt["phase"] != "PREPARED":
        raise ReviewError("X_OPERATOR_CHECK_QUEUE", "Check the existing attempt in Queue.", 409)
    with _lock:
        if _window is not None and _window.poll() is None:
            raise ReviewError("X_OPERATOR_WINDOW_OPEN", "An operator window is already open.", 409)
        # Fixed Python module and separate argv. The HTTP request cannot supply a command or a rates-file path.
        cmd = [sys.executable, "-m", "factory.cli", "x-pilot", "operator-window", "--account", slug,
               "--job-id", receipt["job_id"], "--manifest-sha256", receipt["manifest_sha256"],
               "--user-id", receipt["user_id"]]
        try:
            _window = subprocess.Popen(cmd, cwd=Path(__file__).resolve().parents[1], close_fds=True,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
                env={**os.environ, "FACTORY_DATA_DIR": str(settings.data_dir.resolve()),
                     "FACTORY_CONFIGS_DIR": str(settings.configs_dir.resolve())})
        except OSError:
            raise ReviewError("X_DESKTOP_UNAVAILABLE", "The operator window could not open.", 503) from None
