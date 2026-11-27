"""`factory doctor`: checks the machine and the installation (spec §151).

Each check returns OK, WARN or FAIL with a short explanation. FAIL means the
factory cannot work correctly; WARN means it works with a fallback or a
limitation. Nothing is installed or changed, except for creating the
project's own data directories.
"""

from __future__ import annotations

import platform
import shutil
import socket
import struct
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from factory.backend.core import ffmpeg as ff
from factory.backend.core import gpu as ff_gpu
from factory.backend.settings import Settings

OK, WARN, FAIL = "OK", "WARN", "FAIL"


@dataclass
class Check:
    group: str
    name: str
    status: str
    detail: str


class Doctor:
    def __init__(self, settings: Settings, *, quick: bool = False) -> None:
        self.settings = settings
        self.quick = quick
        self.checks: list[Check] = []
        self.tools: ff.FFmpegTools | None = None

    def add(self, group: str, name: str, status: str, detail: str) -> None:
        self.checks.append(Check(group, name, status, detail))

    def guard(self, group: str, name: str, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:  # a broken check must not hide the others
            self.add(group, name, FAIL, f"check crashed: {type(exc).__name__}: {exc}")

    # -- System ----------------------------------------------------------
    def check_system(self) -> None:
        g = "system"
        is_windows = sys.platform == "win32"
        self.add(g, "os", OK if is_windows else WARN,
                 f"{platform.system()} {platform.release()} ({platform.version()})"
                 + ("" if is_windows else " — the target machine is Windows"))
        ver = sys.version_info
        bits = struct.calcsize("P") * 8
        py_ok = (ver.major, ver.minor) == (3, 11) and bits == 64
        self.add(g, "python", OK if py_ok else FAIL,
                 f"{platform.python_version()} {bits}-bit at {sys.executable}"
                 + ("" if py_ok else " — project requires 64-bit Python 3.11 (AN-2)"))
        in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
        self.add(g, "virtualenv", OK if in_venv else WARN,
                 sys.prefix if in_venv else "not in a virtualenv — run through factory.cmd / uv run")
        try:
            import psutil

            mem = psutil.virtual_memory()
            cpu = psutil.cpu_count(logical=True)
            self.add(g, "cpu", OK, f"{psutil.cpu_count(logical=False)} cores / {cpu} threads")
            self.add(g, "ram", OK if mem.available > 6 * 1024**3 else WARN,
                     f"{mem.total / 1024**3:.1f} GB total, {mem.available / 1024**3:.1f} GB available")
        except ImportError:
            self.add(g, "psutil", FAIL, "psutil not installed")
        try:
            ZoneInfo("Asia/Tashkent")
            self.add(g, "tzdata", OK, "IANA time zones available")
        except Exception as exc:
            self.add(g, "tzdata", FAIL, f"IANA time zones unavailable: {exc}")
        try:
            import keyring

            backend = keyring.get_keyring()
            name = type(backend).__module__ + "." + type(backend).__name__
            fail_backend = "fail" in name.lower() or "null" in name.lower()
            self.add(g, "secrets", WARN if fail_backend else OK, f"keyring backend: {name}")
        except Exception as exc:
            self.add(g, "secrets", WARN, f"keyring unavailable: {exc}")
        if is_windows:
            try:
                import win32api  # noqa: F401  (pywin32: named mutex, job objects)

                self.add(g, "pywin32", OK, "available")
            except ImportError:
                self.add(g, "pywin32", FAIL, "pywin32 not installed")

    # -- Directories and disk -------------------------------------------
    def check_storage(self) -> None:
        g = "storage"
        s = self.settings
        try:
            s.ensure_dirs()
        except OSError as exc:
            self.add(g, "data dirs", FAIL, f"cannot create {s.data_dir}: {exc}")
            return
        for path in s.data_dirs():
            try:
                with tempfile.NamedTemporaryFile(dir=path, prefix=".write-test-", delete=True):
                    pass
            except OSError as exc:
                self.add(g, f"write {path.name}", FAIL, f"{path}: {exc}")
                return
        self.add(g, "data dirs", OK, f"writable: {s.data_dir}")
        non_ascii = any(ord(ch) > 127 for ch in str(s.project_root))
        self.add(g, "project path", WARN if non_ascii else OK,
                 f"{s.project_root}" + (" — non-ASCII characters in path" if non_ascii else ""))
        usage = shutil.disk_usage(s.data_dir)
        free_gb = usage.free / 1024**3
        status = FAIL if free_gb < s.disk_critical_gb else WARN if free_gb < s.disk_warning_gb else OK
        self.add(g, "disk free", status,
                 f"{free_gb:.1f} GB free of {usage.total / 1024**3:.1f} GB "
                 f"(warning < {s.disk_warning_gb:.0f}, critical < {s.disk_critical_gb:.0f})")

    # -- FFmpeg ---------------------------------------------------------
    def check_ffmpeg(self) -> None:
        g = "ffmpeg"
        candidates = self.settings.ffmpeg_candidates()
        self.tools = ff.locate(candidates)
        if self.tools is None:
            self.add(g, "ffmpeg", FAIL,
                     "not found in: " + "; ".join(str(c) for c in candidates)
                     + " — run `factory init --ffmpeg-from <folder with ffmpeg.exe>`")
            return
        tools = self.tools
        preferred = self.settings.project_root / "tools" / "ffmpeg" / "bin"
        location_note = "" if tools.bin_dir == preferred or self.settings.ffmpeg_dir else \
            " — using fallback location; copy it with `factory init --ffmpeg-from ...` (AN-3)"
        line, major = ff.version(tools)
        self.add(g, "ffmpeg", OK if not location_note else WARN, f"{tools.ffmpeg}{location_note}")
        self.add(g, "version", OK if (major or 0) >= 9 else WARN,
                 line + ("" if (major or 0) >= 9 else " — built and tested against FFmpeg 9"))
        self.add(g, "ffprobe", OK if tools.ffprobe else FAIL, str(tools.ffprobe or "missing next to ffmpeg"))

        filters = ff.list_names(tools, "-filters")
        for name in ("ass", "subtitles", "loudnorm", "ebur128", "silencedetect", "blackdetect", "freezedetect", "scdet"):
            self.add(g, f"filter {name}", OK if name in filters else FAIL, "present" if name in filters else "missing")
        encoders = ff.list_names(tools, "-encoders")
        for name, required in (("libx264", True), ("aac", True), ("h264_nvenc", False)):
            present = name in encoders
            self.add(g, f"encoder {name}", OK if present else (FAIL if required else WARN),
                     "present" if present else ("missing" if required else "missing — libx264 fallback"))

        if self.quick:
            return
        with tempfile.TemporaryDirectory(prefix="factory-doctor-") as tmp:
            workdir = Path(tmp)
            (workdir / "graph.txt").write_text("[0:v]scale=320:180[v]", encoding="ascii")
            base = ["-hide_banner", "-nostdin", "-y", "-loglevel", "error"]
            tests = [
                ("run libx264", True, ["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=1",
                                       "-c:v", "libx264", "-preset", "veryfast", "-f", "null", "-"]),
                ("run h264_nvenc", False, ["-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=1",
                                           "-c:v", "h264_nvenc", "-f", "null", "-"]),
                ("run -/filter_complex", True, ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1",
                                                "-/filter_complex", "graph.txt", "-map", "[v]", "-f", "null", "-"]),
                ("run loudnorm", True, ["-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                                        "-af", "loudnorm=I=-14:TP=-1:LRA=7", "-f", "null", "-"]),
            ]
            for name, required, args in tests:
                result = ff.run(tools.ffmpeg, base + args, timeout=60, cwd=workdir)
                if result.ok:
                    self.add(g, name, OK, "works")
                else:
                    tail = (result.stderr.strip().splitlines() or ["no output"])[-1][:160]
                    self.add(g, name, FAIL if required else WARN, tail)

    # -- GPU ------------------------------------------------------------
    def check_gpu(self) -> None:
        g = "gpu"
        if ff_gpu.find_nvidia_smi() is None:
            self.add(g, "nvidia-smi", WARN, "not found — GPU work will use CPU fallbacks")
            return
        info = ff_gpu.query_gpu()
        if info is None:
            self.add(g, "nvidia-smi", WARN, "query failed")
            return
        self.add(g, "gpu", OK, f"{info.name}, driver {info.driver}")
        self.add(g, "vram", OK if info.free_mb >= 4000 else WARN,
                 f"{info.free_mb} MiB free of {info.total_mb} MiB ({info.used_mb} MiB used by other apps)")

    # -- Database -------------------------------------------------------
    def check_database(self) -> None:
        g = "database"
        from sqlalchemy import text

        from factory.backend.database.base import make_engine
        from factory.backend.database.migrate import startup_schema

        url = self.settings.db_url
        schema = startup_schema(self.settings.db_path, url)
        detail = f"at {schema.current}, head {schema.head}"
        self.add(g, "migrations", FAIL if schema.action else OK,
                 f"{detail} — {schema.action}" if schema.action else detail)
        if schema.action:
            return
        engine = make_engine(url)
        try:
            with engine.connect() as conn:
                mode = conn.execute(text("PRAGMA journal_mode")).scalar()
                timeout = conn.execute(text("PRAGMA busy_timeout")).scalar()
                fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
                version = conn.execute(text("select sqlite_version()")).scalar()
            pragmas_ok = str(mode).lower() == "wal" and int(timeout) == 5000 and int(fk) == 1
            self.add(g, "sqlite", OK if pragmas_ok else FAIL,
                     f"SQLite {version}, journal_mode={mode}, busy_timeout={timeout}, foreign_keys={fk}")
        finally:
            engine.dispose()

    # -- Queue and workers (Phase 3) -------------------------------------
    def check_queue(self) -> None:
        g = "queue"
        from factory.backend.database.base import make_engine
        from factory.backend.jobs.control import get_kill_switch
        from factory.backend.jobs.queue import JobQueue
        from factory.backend.workers.gpu_lock import gpu_lock_status
        from factory.backend.database.migrate import startup_schema
        from factory.backend.workers.registry import live_workers

        url = self.settings.db_url
        schema = startup_schema(self.settings.db_path, url)
        if schema.action:
            self.add(g, "queue", WARN, f"skipped until the database is ready. {schema.action}")
            return
        engine = make_engine(url)
        try:
            switch = get_kill_switch(engine)
            self.add(g, "kill switch", WARN if switch.get("engaged") else OK,
                     "ENGAGED — no new jobs start (`factory kill-switch off`)" if switch.get("engaged") else "off")
            counts = JobQueue(engine).counts()
            totals: dict[str, int] = {}
            for states in counts.values():
                for state, n in states.items():
                    totals[state] = totals.get(state, 0) + n
            stuck = totals.get("DEAD_LETTER", 0) + totals.get("FAILED", 0)
            summary = ", ".join(f"{k}={v}" for k, v in sorted(totals.items())) or "empty"
            self.add(g, "jobs", WARN if stuck else OK,
                     summary + (" — see `factory queue status`" if stuck else ""))
            self.add(g, "workers", OK, f"{len(live_workers(engine))} registered as running")
            for lock in gpu_lock_status(engine):
                bad = lock["state"] == "STALE"
                self.add(g, f"gpu lock {lock['lock_name']}", WARN if bad else OK,
                         lock["state"] + (" — run `factory recover`" if bad else ""))
        finally:
            engine.dispose()

    def check_process_isolation(self) -> None:
        g = "queue"
        from factory.backend.workers.jobobject import create_container

        container = create_container(max_cores=self.settings.worker_max_cores)
        try:
            if container.kills_on_close:
                self.add(g, "job object", OK, "Windows Job Object with kill-on-close works")
            else:
                self.add(g, "job object", WARN if sys.platform == "win32" else OK,
                         "POSIX process groups (Job Objects exist only on Windows)")
        finally:
            container.close()

    # -- Network ports --------------------------------------------------
    def check_ports(self) -> None:
        g = "ports"
        for port, label in ((self.settings.port, "API"), (self.settings.ui_dev_port, "UI dev server")):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.5)
                in_use = sock.connect_ex((self.settings.host if self.settings.host != "localhost" else "127.0.0.1", port)) == 0
            self.add(g, f"{label} {port}", OK if not in_use else WARN,
                     "free" if not in_use else "in use (fine if the factory itself is running)")

    def run_all(self) -> list[Check]:
        self.guard("system", "system", self.check_system)
        self.guard("storage", "storage", self.check_storage)
        self.guard("ffmpeg", "ffmpeg", self.check_ffmpeg)
        self.guard("gpu", "gpu", self.check_gpu)
        self.guard("database", "database", self.check_database)
        self.guard("queue", "queue", self.check_queue)
        self.guard("queue", "job object", self.check_process_isolation)
        self.guard("ports", "ports", self.check_ports)
        return self.checks


def summarize(checks: list[Check]) -> dict[str, int]:
    return {status: sum(1 for c in checks if c.status == status) for status in (OK, WARN, FAIL)}


def render_text(checks: list[Check]) -> str:
    lines: list[str] = []
    group = None
    for check in checks:
        if check.group != group:
            group = check.group
            lines.append(f"\n[{group}]")
        lines.append(f"  {check.status:<4}  {check.name:<22} {check.detail}")
    counts = summarize(checks)
    lines.append(f"\n{counts[OK]} OK, {counts[WARN]} WARN, {counts[FAIL]} FAIL")
    return "\n".join(lines)


def as_dicts(checks: list[Check]) -> list[dict[str, str]]:
    return [asdict(c) for c in checks]
