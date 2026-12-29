"""Locate and call FFmpeg/FFprobe by absolute path (never via PATH)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from factory.backend.core import process
from factory.backend.core.atomic import sha256_file

EXE = ".exe" if sys.platform == "win32" else ""
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class FFmpegTools:
    ffmpeg: Path
    ffprobe: Path | None

    @property
    def bin_dir(self) -> Path:
        return self.ffmpeg.parent


def locate(candidates: list[Path]) -> FFmpegTools | None:
    for directory in candidates:
        ffmpeg = directory / f"ffmpeg{EXE}"
        if ffmpeg.is_file():
            ffprobe = directory / f"ffprobe{EXE}"
            return FFmpegTools(ffmpeg=ffmpeg, ffprobe=ffprobe if ffprobe.is_file() else None)
    return None


@dataclass(frozen=True)
class RunResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


TIMEOUT_RC = -1
CANCELLED_RC = -2
POLL_S = 0.2


def run(exe: Path, args: list[str], *, timeout: float = 60.0, cwd: Path | None = None,
        cancel: threading.Event | None = None, env: dict[str, str] | None = None) -> RunResult:
    """Run a tool with explicit decoding; never a shell, never an LLM-built string.

    A timeout returns ``TIMEOUT_RC`` and a set ``cancel`` event ``CANCELLED_RC`` (polled every ``POLL_S``); both kill
    the whole process tree first, because a package-manager shim may run the real binary as its child. The tree is
    the tool's descendants as last seen while polling (so one whose parent already exited is still killed) and, on
    POSIX, the tool's own process group; the worker's Job Object stays the last line (report section C)."""
    env = dict(os.environ if env is None else env)
    env.setdefault("PYTHONUTF8", "1")
    proc = subprocess.Popen([str(exe), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env,
                            stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW, start_new_session=os.name != "nt")
    identity = process.identify(proc.pid)
    seen: set[process.ProcessIdentity] = set()
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                out, err = proc.communicate(timeout=min(POLL_S, max(deadline - time.monotonic(), 0.0)))
                break
            except subprocess.TimeoutExpired:
                if identity is not None:
                    seen.update(process.descendants(identity))
                if cancel is not None and cancel.is_set():
                    _kill(proc, identity, seen)
                    return RunResult(returncode=CANCELLED_RC, stdout="", stderr="cancelled")
                if time.monotonic() >= deadline:
                    _kill(proc, identity, seen)
                    return RunResult(returncode=TIMEOUT_RC, stdout="", stderr=f"timeout after {timeout}s")
    except BaseException:
        _kill(proc, identity, seen)
        raise
    return RunResult(
        returncode=proc.returncode,
        stdout=out.decode("utf-8", errors="replace"),
        stderr=err.decode("utf-8", errors="replace"),
    )


KILL_DRAIN_S = 5.0


def _kill(proc: subprocess.Popen, identity: process.ProcessIdentity | None,
          seen: set[process.ProcessIdentity]) -> None:
    """Kill the tool and every descendant seen (never a reused PID: an identity carries its create time), then reap it.
    The final pipe drain is bounded: a survivor that still holds the pipes cannot hang the caller."""
    if identity is not None:
        seen = seen | set(process.descendants(identity))
        process.kill_tree(identity.pid, identity.create_time)
    for child in seen:
        process.kill_tree(child.pid, child.create_time)
    if os.name != "nt":
        try:
            os.killpg(proc.pid, signal.SIGKILL)          # the tool's own session (start_new_session)
        except (ProcessLookupError, PermissionError):
            pass
    if proc.poll() is None:
        proc.kill()
    try:
        proc.communicate(timeout=KILL_DRAIN_S)
    except subprocess.TimeoutExpired:
        pass


def version(tools: FFmpegTools) -> tuple[str, int | None]:
    """Return the first version line and the major version number, if it parses."""
    result = run(tools.ffmpeg, ["-hide_banner", "-version"], timeout=20)
    line = (result.stdout or result.stderr).splitlines()[0] if (result.stdout or result.stderr) else ""
    match = re.search(r"version\s+n?(\d+)\.", line)
    return line, int(match.group(1)) if match else None


@dataclass(frozen=True)
class Fingerprint:
    sha256: str          # the build identity a producer key may commit to
    version_line: str    # human-readable, for provenance


def normalized_version_text(text: str) -> str:
    """``ffmpeg -version`` output in canonical form: one line ending, no trailing whitespace, no empty lines."""
    lines = (line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    return "\n".join(line for line in lines if line)


def fingerprint_of(executable_sha256: str, version_text: str) -> str:
    """The canonical implementation identity: sha256 of the sorted, compact JSON of the executable's sha256 and the
    normalized ``-version`` text (the producer-key canonical form). No path, no timestamp."""
    payload = {"executable_sha256": executable_sha256, "version_text": normalized_version_text(version_text)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


_FINGERPRINTS: dict[tuple[str, int, int, int], Fingerprint] = {}
_FINGERPRINTS_LOCK = threading.Lock()

# A Chocolatey (ShimGen) shim redirects to its target. It is small and carries its own ``--shimgen-*`` switches in its
# strings (UTF-16 in a .NET image); ``--shimgen-noop`` reports the target without running it:
#   [shim]: Set up Shim to run with the following parameters:
#     path to executable: <target>
# Compiled ShimGen strings omit CLI leading dashes; both bare and --prefixed forms must be detected.
SHIM_MARKER = "shimgen-"
SHIM_MAX_BYTES = 16 * 1024**2
_SHIM_TARGET = re.compile(r"^\s*path to executable:\s*(.+?)\s*$", re.MULTILINE)


def _looks_like_shim(path: Path) -> bool:
    if path.stat().st_size > SHIM_MAX_BYTES:                # a shim is a few hundred KB; a static FFmpeg is far larger
        return False
    data = path.read_bytes().lower()
    return SHIM_MARKER.encode("ascii") in data or SHIM_MARKER.encode("utf-16-le") in data


def encoding_binary(exe: Path, tool: str = "ffmpeg") -> Path | None:
    """The binary that actually runs when ``exe`` runs: ``exe`` itself, or the target of a Chocolatey shim. None when
    a shim's target cannot be resolved to exactly one existing ``tool`` file (``ffmpeg`` or ``ffprobe``) that is not a
    shim itself (then nothing is fingerprinted: never the shim's own bytes)."""
    try:
        if not _looks_like_shim(exe):
            return exe
    except OSError:
        return None
    result = run(exe, ["--shimgen-noop"], timeout=20)
    report = f"{result.stdout}\n{result.stderr}"
    targets = _SHIM_TARGET.findall(report)
    if "[shim]" not in report or len(targets) != 1:
        return None
    target = Path(targets[0].strip().strip('"'))
    if not target.is_absolute():
        target = exe.parent / target
    try:
        target = target.resolve(strict=True)
        if not target.is_file() or target.stem.lower() != tool or target == exe.resolve() \
                or _looks_like_shim(target):
            return None
    except OSError:
        return None
    return target


TOOLS = ("ffmpeg", "ffprobe")


def _fresh_binary_sha256(path: Path) -> str:
    """Stream a newly opened, blocking file with one reusable buffer per full read."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(tools: FFmpegTools, tool: str = "ffmpeg", *, fresh: bool = False) -> Fingerprint | None:
    """The implementation of ``tool`` (``ffmpeg`` or ``ffprobe``) behind ``tools``: ``fingerprint_of`` the bytes of the
    binary that runs (``encoding_binary``: the target of a Chocolatey shim, never the shim) and its normalized output of
    ``-version``
    (version, compiler, configure flags, linked library versions). The same bytes give the same fingerprint wherever
    they are installed; other bytes or another build text give another. None when the binary or its output cannot be
    read.

    Cached per process under that binary's path, size, mtime and inode: those only decide whether it must be hashed
    again (a replaced binary gets a new entry) and never enter the fingerprint. Fresh mode bypasses this hint
    cache and hashes before and after -version, refusing changes observed during that call. Execution gates must use
    fresh=True; the default remains the S1 discovery cache."""
    if tool not in TOOLS:
        raise ValueError(f"not an FFmpeg tool: {tool!r}")
    exe = tools.ffmpeg if tool == "ffmpeg" else tools.ffprobe
    binary = encoding_binary(exe, tool) if exe is not None else None
    if binary is None:
        return None
    try:
        stat = binary.stat()
    except OSError:
        return None
    cache_key = (str(binary), stat.st_size, stat.st_mtime_ns, stat.st_ino)
    with _FINGERPRINTS_LOCK:
        cached = _FINGERPRINTS.get(cache_key)
    if cached is not None and not fresh:
        return cached
    try:
        before_sha256 = _fresh_binary_sha256(binary) if fresh else None
    except OSError:
        return None
    result = run(binary, ["-hide_banner", "-version"], timeout=20)
    text = normalized_version_text(result.stdout)
    if not result.ok or not text.startswith(f"{tool} version "):
        return None
    try:
        executable_sha256 = _fresh_binary_sha256(binary) if fresh else sha256_file(binary)
    except OSError:
        return None
    if fresh and before_sha256 != executable_sha256:
        return None                         # changed during -version: no trustworthy execution identity
    found = Fingerprint(fingerprint_of(executable_sha256, text), text.split("\n", 1)[0])
    with _FINGERPRINTS_LOCK:
        _FINGERPRINTS[cache_key] = found
    return found


def list_names(tools: FFmpegTools, flag: str) -> set[str]:
    """Names from `-filters` or `-encoders` output."""
    result = run(tools.ffmpeg, ["-hide_banner", flag], timeout=20)
    names: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and re.fullmatch(r"[A-Z.|]{2,}", parts[0]):
            names.add(parts[1])
    return names
