"""Measure local MP4 shot boundaries on the source frame clock."""
from __future__ import annotations

import json
from bisect import bisect_left
from fractions import Fraction
from pathlib import Path
from threading import Event

from factory.backend.core import ffmpeg
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.pipeline.prepare import _ratio, _rotation, _scene_times
from factory.backend.workers.context import JobCancelled

SCHEMA = "factory.reference-video.v1"
MAX_DURATION_US = 120_000_000
MAX_SHOTS = 20
MAX_FRAMES = 20_000
MAX_THUMBNAIL_BYTES = 192 * 1024
DEADLINE_S = 30
MP4_INPUT = ("-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0")


def _run(binary: Path, args: list[str], workdir: Path, cancel: Event | None) -> str:
    result = ffmpeg.run(binary, ["-v", "error", *args], cwd=workdir, timeout=DEADLINE_S, cancel=cancel)
    if result.returncode == ffmpeg.CANCELLED_RC:
        raise JobCancelled("Reference analysis cancelled")
    if result.returncode == ffmpeg.TIMEOUT_RC:
        raise TransientJobError("REFERENCE_TIMEOUT")
    if not result.ok:
        raise PermanentJobError("REFERENCE_DECODE_FAILED")
    return result.stdout


def _cut_frames(cuts: list[int], pts_us: list[int]) -> list[int]:
    picked = set()
    for cut in cuts:
        if cut <= 0:
            continue
        exact = bisect_left(pts_us, cut)
        if exact < len(pts_us) and pts_us[exact] == cut:
            picked.add(exact)
            continue
        # FFmpeg's textual filter metadata may round the presentation clock.
        first = bisect_left(pts_us, cut - 100)
        if bisect_left(pts_us, cut + 101) - first != 1:
            raise PermanentJobError("REFERENCE_CLOCK_UNSUPPORTED")
        picked.add(first)
    return sorted(picked - {0})


def measure(source: Path, tools: ffmpeg.FFmpegTools, workspace: Path, *,
            cancel: Event | None = None, include_cut_neighbors: bool = True) -> tuple[dict, dict[int, Path]]:
    """Return measured fields and local thumbnail paths. The caller owns storage and rights."""
    if tools.ffmpeg is None or tools.ffprobe is None:
        raise PermanentJobError("REFERENCE_FFMPEG_MISSING")
    files = json.loads(_run(tools.ffprobe, [*MP4_INPUT, "-show_format", "-show_streams", "-of", "json", str(source)],
                            workspace, cancel))
    video = next((stream for stream in files.get("streams", []) if stream["codec_type"] == "video"
                  and not stream.get("disposition", {}).get("attached_pic")), None)
    if video is None or not all(0 < video.get(dimension, 0) <= 4096 for dimension in ("width", "height")):
        raise PermanentJobError("REFERENCE_VIDEO_UNSUPPORTED")
    try:
        clock = Fraction(video["time_base"])
        duration_us = round(int(video["duration_ts"]) * clock * 1_000_000)
        start = Fraction(files["format"].get("start_time", "0"))
    except (KeyError, OverflowError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise PermanentJobError("REFERENCE_CLOCK_UNSUPPORTED") from exc
    if not 0 < duration_us <= MAX_DURATION_US:
        raise PermanentJobError("REFERENCE_DURATION_UNSUPPORTED")
    if start or clock <= 0:
        raise PermanentJobError("REFERENCE_CLOCK_UNSUPPORTED")
    stream_id = video["index"]
    info = {"duration_us": duration_us, "video_stream_index": stream_id}
    method, cuts = _scene_times(tools, source, info, workspace, lambda: False, input_options=MP4_INPUT,
                                timeout=DEADLINE_S, cancel=cancel)
    if cancel is not None and cancel.is_set():
        raise JobCancelled("Reference analysis cancelled")
    if method == "none":
        raise PermanentJobError("REFERENCE_SCENE_SCAN_FAILED")

    frames = json.loads(_run(tools.ffprobe, [
        *MP4_INPUT, "-select_streams", str(stream_id), "-show_frames", "-show_entries",
        "frame=best_effort_timestamp", "-of", "json", str(source),
    ], workspace, cancel)).get("frames", [])
    try:
        ticks = [int(frame["best_effort_timestamp"]) for frame in frames]
    except (ValueError, KeyError) as exc:
        raise PermanentJobError("REFERENCE_CLOCK_UNSUPPORTED") from exc
    times = [round(pts * clock * 1_000_000) for pts in ticks]
    if (not times or len(times) > MAX_FRAMES or times[0] != 0 or duration_us <= times[-1]
            or any(a >= b for a, b in zip(times, times[1:]))):
        raise PermanentJobError("REFERENCE_CLOCK_UNSUPPORTED")

    suggestions = _cut_frames(cuts, times)
    if len(suggestions) >= MAX_SHOTS:
        raise PermanentJobError("REFERENCE_TOO_MANY_CUTS")
    edges = [0, *suggestions, len(times)]
    picks = {frame for a, b in zip(edges, edges[1:]) for frame in (a, (a + b - 1) // 2, b - 1)}
    if include_cut_neighbors:
        picks.update(n + 1 for n in suggestions if n + 1 < len(times))
    # Each candidate has its actual image. No time-based seek or duplicate-last fallback.
    ordered = sorted(picks)
    select = "+".join(f"eq(n\\,{n})" for n in ordered)
    thumbnail_size = "scale=480:480:force_original_aspect_ratio=decrease:force_divisible_by=2"
    _run(tools.ffmpeg, ["-nostdin", *MP4_INPUT, "-i", str(source), "-map", f"0:{stream_id}",
                        "-an", "-sn", "-dn", "-vf", f"select={select},{thumbnail_size}", "-fps_mode", "passthrough",
                        "-q:v", "3", str(workspace / "pick-%06d.jpg")], workspace, cancel)
    images = sorted(workspace.glob("pick-*.jpg"))
    if len(images) != len(ordered) or any(not 0 < image.stat().st_size <= MAX_THUMBNAIL_BYTES for image in images):
        raise PermanentJobError("REFERENCE_FRAMES_INCOMPLETE")
    aspect = Fraction(video["width"], video["height"]) * (_ratio(video.get("sample_aspect_ratio")) or 1)
    if _rotation(video) in (90, 270):
        aspect = 1 / aspect
    ratio = "1:1" if aspect == 1 else "16:9" if aspect > 1 else "9:16"
    return {
        "schema": SCHEMA, "method": method, "duration_us": duration_us, "video_time_base": video["time_base"],
        "decoded_frame_count": len(times), "has_audio": any(s["codec_type"] == "audio" for s in files["streams"]),
        "ratio": ratio,
        "suggested_cuts": suggestions,
        "frames": [{"ordinal": n, "source_pts": ticks[n], "source_us": times[n]} for n in ordered],
    }, dict(zip(ordered, images, strict=True))
