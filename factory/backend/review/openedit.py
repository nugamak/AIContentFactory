"""Optional offline OpenEdit finishing for an immutable Review edit."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from typing import Literal

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.core.ids import hash_payload
from factory.backend.review.sidecar import serialize
from factory.backend.review.pause_cuts import Timeline
from factory.backend.selection.transcript_view import TranscriptView, sanitize_label

ALGO = "s2.approval.openedit/1"
WHOLE_ALGO = "s2.approval.openedit.whole-edl/1"
VERSION = "0.11.2"
MAX_LENGTH_US = 30_000_000
DIGEST = re.compile(r"[a-f0-9]{64}")


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quality: Literal["balanced", "high"] = "balanced"
    preset: Literal["highlight", "compact"] = "highlight"
    safe_zone: Literal["shorts", "reels", "tiktok"] = "shorts"


class OpenEditError(ValueError):
    """The selected local runtime or finishing operation cannot produce a master."""


def validate(value: object) -> dict:
    if (not isinstance(value, dict) or set(value) != {"options", "runtime_sha256", "rights_version"}
            or not isinstance(value["runtime_sha256"], str) or not DIGEST.fullmatch(value["runtime_sha256"])
            or type(value["rights_version"]) is not int or value["rights_version"] < 1):
        raise ValueError("Invalid frozen OpenEdit configuration")
    options = Options.model_validate(value["options"]).model_dump()
    if options != value["options"]:
        raise ValueError("Incomplete frozen OpenEdit options")
    return {**value, "options": options}


def runtime_sha(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        if path.is_file() and path.stat().st_size <= 16_384:
            return sha256_file(path)
    except OSError:
        pass
    return None


def _path(value: object) -> Path:
    if not isinstance(value, str):
        raise ValueError("Invalid runtime path")
    path = Path(value)
    if not path.is_absolute() or path.is_symlink() or path.resolve(strict=True) != path:
        raise ValueError("Runtime paths must be absolute, canonical and free of links")
    return path


def tree_sha(path: Path, check_cancelled=lambda: None) -> str:
    """Fingerprint the entire local package tree, including transitive JS and notices."""
    entries = []
    for member in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
        check_cancelled()
        if member.is_symlink() or member.resolve(strict=True) != member or len(entries) >= 5000:
            raise ValueError("Invalid OpenEdit package tree")
        if member.is_file():
            entries.append([member.relative_to(path).as_posix(), sha256_file(member)])
        elif not member.is_dir():
            raise ValueError("Unexpected OpenEdit package entry")
    return hash_payload(entries)


@dataclass(frozen=True)
class Runtime:
    node: Path
    chrome: Path
    cli: Path
    libraries: Path | None


def runtime(path: Path | None, expected: str, check_cancelled) -> Runtime:
    try:
        if runtime_sha(path) != expected or path is None:
            raise ValueError("Manifest identity changed")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Manifest identity changed")
        info = json.loads(raw)
        if type(info["schema"]) is not int or info["schema"] != 1 or info["openedit"] != VERSION:
            raise ValueError("Unexpected manifest version")
        paths = {name: _path(info[name]["path"]) for name in ("node", "chrome", "package")}
        for name in ("node", "chrome"):
            check_cancelled()
            if sha256_file(paths[name]) != info[name]["sha256"]:
                raise ValueError(f"{name} fingerprint changed")
        package = paths["package"]
        if tree_sha(package, check_cancelled) != info["package"]["sha256"]:
            raise ValueError("OpenEdit package fingerprint changed")
        metadata = json.loads((package / "package.json").read_bytes())
        if (metadata["name"], metadata["version"], metadata["license"]) != ("@veedstudio/openedit-cli", VERSION, "Apache-2.0"):
            raise ValueError("Unexpected OpenEdit package metadata")
        if ("Apache License" not in (package / "LICENSE").read_text(encoding="utf-8")
                or "VEED" not in (package / "NOTICE").read_text(encoding="utf-8")):
            raise ValueError("Required OpenEdit license or NOTICE is missing")
        libraries = None
        if entry := info.get("libraries"):
            libraries = _path(entry["path"])
            if tree_sha(libraries, check_cancelled) != entry["sha256"]:
                raise ValueError("Runtime library fingerprint changed")
        return Runtime(paths["node"], paths["chrome"], package / "cli/dist/cli.js", libraries)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise OpenEditError("The pinned OpenEdit runtime is not available or fails its manifest check") from error

# Conservative layout margins in the Factory's fixed vertical export, in pixels.
SAFE_ZONES = {"shorts": (96, 188, 360), "reels": (104, 168, 420), "tiktok": (96, 206, 420)}
CRF = {"balanced": "22", "high": "18"}


def timed_words(view: TranscriptView, bounds: dict, overrides: dict, *, timeline: Timeline = Timeline(())) -> dict:
    start, end = bounds["start_us"], bounds["end_us"]
    if not 0 <= bounds["first_word"] <= bounds["last_word"] < len(view.words):
        raise OpenEditError("Caption word range outside the bound transcript")
    segments: dict[int, list[dict]] = {}
    for index in range(bounds["first_word"], bounds["last_word"] + 1):
        word = view.words[index]
        left, right = max(start, word.start_us), min(end, word.end_us)
        text = sanitize_label(overrides.get(str(index), word.text), 128)
        if left < right and text:
            segments.setdefault(word.seg, []).append({
                "word": " " + text,
                "start": timeline.relative_us(left - start) / 1_000_000,
                "end": timeline.relative_us(right - start) / 1_000_000,
            })
    if not segments:
        raise OpenEditError("Nothing to subtitle in the selected clip")
    return {"language": view.language, "segments": [
        {"start": words[0]["start"], "end": max(w["end"] for w in words),
         "text": "".join(w["word"] for w in words), "words": words}
        for words in segments.values()
    ]}


def subrip(frozen: dict, view: TranscriptView, bounds: dict, *, timeline: Timeline = Timeline(())) -> str:
    """Export the word clock supplied to the OpenEdit renderer as plain SubRip cues."""
    transcript = timed_words(view, bounds, frozen.get("overrides", {}), timeline=timeline)
    limit_ms = timeline.relative_us(bounds["end_us"] - bounds["start_us"]) // 1000
    cues = []
    for segment in transcript["segments"]:
        for word in segment["words"]:
            start = round(word["start"] * 1000)
            end = min(limit_ms, round(word["end"] * 1000))
            if start < end:
                cues.append((start, end, word["word"].strip()))
    if not cues:
        raise OpenEditError("Nothing to subtitle at millisecond resolution")
    return serialize(cues, "srt")


def _page(options: dict, word_count: int) -> str:
    left, right, bottom = SAFE_ZONES[options["safe_zone"]]
    size = 68 if options["preset"] == "highlight" else 56
    ink = "#b0f2c9" if options["preset"] == "highlight" else "#ffffff"
    return f"""<!doctype html>
<meta charset="utf-8">
<style>
@font-face {{ font-family: FactoryInter; src: url(Inter-Regular.ttf); }}
html, body {{ margin: 0; background: transparent; }}
#stage {{ position: relative; width: 1080px; height: 1920px; font-family: FactoryInter, sans-serif; }}
[data-captions] {{ position: absolute; left: {left}px; right: {right}px; bottom: {bottom}px;
    color: #fff; background: #101714ed; text-align: center; padding: 18px 22px;
    font-size: {size}px; line-height: 1.24; border-radius: 16px; overflow-wrap: anywhere; }}
[data-captions]:empty {{ visibility: hidden; }}
[data-word][data-state="now"] {{ color: {ink}; text-decoration: underline; text-underline-offset: .15em; }}
</style>
<main id="stage" data-stage data-stateless>
<div data-captions data-lines="2" data-words="{word_count}"></div>
</main>
<script src="captions.js"></script>
"""


def render(rt: Runtime, tools: ffmpeg.FFmpegTools, directory: Path, footage: Path, silent: Path,
           word_data: dict | None, font: Path, font_sha: str | None, words_per_line: int, options: dict,
           duration_us: int, cancel, check_cancelled) -> None:
    if tools.ffprobe is None or not 1_000_000 <= duration_us <= MAX_LENGTH_US:
        raise OpenEditError("OpenEdit supports clips up to 30 seconds with a local FFmpeg pair")
    directory.mkdir()
    page, state = directory / "page", directory / "state"
    state.mkdir()
    if word_data is None:
        # The caption renderer rejects transparent pages. Use OpenEdit's EDL
        # compositor for the complete uncropped speech take, without adding text.
        edl = {"sources": {"take": str(footage.resolve())}, "ranges": [
            {"source": "take", "start": 0, "end": duration_us / 1_000_000, "mute": True},
        ]}
        (directory / "whole.json").write_text(json.dumps(edl), encoding="utf-8")
        commands = [(["apply-edl", "--edl", "whole.json", "--out", str(silent.resolve()),
                      "--fit", "letterbox", "--crf", CRF[options["quality"]], "--keep-levels"], 120.0)]
    else:
        page.mkdir()
        font_bytes = font.read_bytes()
        if hashlib.sha256(font_bytes).hexdigest() != font_sha:
            raise OpenEditError("The pinned caption font failed its SHA-256 check")
        (page / "Inter-Regular.ttf").write_bytes(font_bytes)
        (directory / "words.json").write_text(json.dumps(word_data, ensure_ascii=False), encoding="utf-8")
        (page / "stage.html").write_text(_page(options, words_per_line), encoding="utf-8")
        commands = [
            (["captions", "words.json", "--out", "page/captions.js"], 20.0),
            (["render", "page/stage.html", "--footage", str(footage.resolve()), "--out", str(silent.resolve()),
              "--duration", f"{duration_us / 1_000_000:.6f}", "--fps", "30", "--workers", "1",
              "--width", "1080", "--height", "1920", "--crf", CRF[options["quality"]]], 210.0),
        ]
    # Keep browser-required system paths, without inheriting credentials, cloud
    # options or package hooks. OpenEdit gets a new profile and private state.
    system = ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "USERPROFILE", "APPDATA",
              "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "TEMP", "TMP", "HOME")
    env = {key: os.environ[key] for key in system if key in os.environ}
    env.update(NO_UPDATE_NOTIFIER="1", OPEN_EDIT_ROOT=str(directory), OPENEDIT_STATE_DIR=str(state),
               OPENEDIT_FFMPEG=str(tools.ffmpeg), OPENEDIT_FFPROBE=str(tools.ffprobe), OPENEDIT_CHROME=str(rt.chrome),
               OPEN_EDIT_SPEAKER_CUTOUT="0", HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9",
               NO_PROXY="127.0.0.1,localhost")
    if rt.libraries is not None:
        env["LD_LIBRARY_PATH"] = str(rt.libraries)
    for args, deadline in commands:
        check_cancelled()
        result = ffmpeg.run(rt.node, [str(rt.cli), *args], cwd=directory, timeout=deadline, cancel=cancel, env=env)
        check_cancelled()
        if not result.ok:
            raise OpenEditError(f"OpenEdit {args[0]} failed (exit {result.returncode})")
    if not silent.is_file() or silent.stat().st_size == 0:
        raise OpenEditError("OpenEdit did not produce video")
