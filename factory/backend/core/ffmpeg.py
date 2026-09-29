"""Locate and call FFmpeg/FFprobe by absolute path (never via PATH)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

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


def run(exe: Path, args: list[str], *, timeout: float = 60.0, cwd: Path | None = None) -> RunResult:
    """Run a tool with explicit decoding; never a shell, never an LLM-built string."""
    env = dict(os.environ)
    env.setdefault("PYTHONUTF8", "1")
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return RunResult(returncode=-1, stdout="", stderr=f"timeout after {exc.timeout}s")
    return RunResult(
        returncode=proc.returncode,
        stdout=proc.stdout.decode("utf-8", errors="replace"),
        stderr=proc.stderr.decode("utf-8", errors="replace"),
    )


def version(tools: FFmpegTools) -> tuple[str, int | None]:
    """Return the first version line and the major version number, if it parses."""
    result = run(tools.ffmpeg, ["-hide_banner", "-version"], timeout=20)
    line = (result.stdout or result.stderr).splitlines()[0] if (result.stdout or result.stderr) else ""
    match = re.search(r"version\s+n?(\d+)\.", line)
    return line, int(match.group(1)) if match else None


def list_names(tools: FFmpegTools, flag: str) -> set[str]:
    """Names from `-filters` or `-encoders` output."""
    result = run(tools.ffmpeg, ["-hide_banner", flag], timeout=20)
    names: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and re.fullmatch(r"[A-Z.|]{2,}", parts[0]):
            names.add(parts[1])
    return names
