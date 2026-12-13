"""Bounded reference-video prototype. Add the Factory root to PYTHONPATH."""
from __future__ import annotations

import argparse
from bisect import bisect_left
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, UUID, uuid5

from factory.backend.core import ffmpeg
from factory.backend.creative.contracts import Plan
from factory.backend.pipeline.prepare import _probe, _scene_times


def _us(seconds: str) -> int:
    return round(Decimal(seconds) * 1_000_000)


def _run(binary: Path, args: list[str], workspace: Path) -> str:
    result = ffmpeg.run(binary, args, timeout=30, cwd=workspace)
    if not result.ok:
        raise RuntimeError(f"{binary.name} failed with status {result.returncode}: {result.stderr[-500:]}")
    return result.stdout


def build_draft(source: Path, target: Path, tools: ffmpeg.FFmpegTools, character_id: UUID,
                character_version: int = 1) -> dict:
    """Write an evidence bundle and an editable draft after all measured frames exist."""
    source, target = source.resolve(strict=True), target.resolve()
    if target.exists() or not target.parent.is_dir():
        raise ValueError("Choose a new output directory under an existing parent")
    if not source.is_file() or source.stat().st_size > 256 * 1024**2:
        raise ValueError("The prototype accepts a local file up to 256 MiB")
    files = _probe(tools, source)
    streams = files["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    info = files["format"]
    duration_us = _us(info["duration"])
    if video is None or not 0 < duration_us <= 120_000_000 or _us(info.get("start_time", "0")):
        raise ValueError("Use a clip up to two minutes with a zero-based video timeline")
    with source.open("rb") as media:
        source_hash = hashlib.file_digest(media, "sha256").hexdigest()

    with TemporaryDirectory(prefix="reference-probe-", dir=target.parent) as temp:
        workspace = Path(temp)
        bundle = workspace / "bundle"
        bundle.mkdir()
        media_info = {"duration_us": duration_us, "video_stream_index": video["index"]}
        method, cuts = _scene_times(tools, source, media_info, workspace, lambda: False)
        if method == "none":
            raise RuntimeError("Scene detection did not complete")
        timeline = json.loads(_run(tools.ffprobe, [
            "-v", "error", "-select_streams", str(video["index"]), "-show_frames", "-show_entries",
            "frame=best_effort_timestamp,best_effort_timestamp_time", "-of", "json", str(source),
        ], workspace))["frames"]
        pts = [_us(frame["best_effort_timestamp_time"]) for frame in timeline]
        if not pts or len(pts) > 20_000 or pts[0] != 0 or duration_us <= pts[-1]:
            raise ValueError("Unsupported decoded frame clock")
        if any(a >= b for a, b in zip(pts, pts[1:])):
            raise ValueError("Decoded frame times must increase strictly")
        edges = [0]
        for cut in cuts:
            if cut <= 0:
                continue
            matches = range(bisect_left(pts, cut - 100), bisect_left(pts, cut + 101))
            if len(matches) != 1:
                raise ValueError(f"No unique decoded frame for scene boundary {cut} us")
            edges.append(matches.start)
        edges = sorted(set(edges)) + [len(pts)]
        if len(edges) > 21:
            raise ValueError("The draft exceeds the existing 20-shot plan limit")
        scenes = []
        picks = set()
        for first, end in zip(edges, edges[1:]):
            frames = sorted({first, (first + end - 1) // 2, end - 1})
            picks.update(frames)
            scenes.append({"scene_id": str(uuid5(NAMESPACE_URL, f"{source_hash}:{first}")),
                           "start_frame": first, "end_frame_exclusive": end,
                           "start_us": pts[first], "end_us": pts[end] if end < len(pts) else duration_us,
                           "frames": [{"ordinal": frame, "source_pts": int(timeline[frame]["best_effort_timestamp"]),
                                       "source_us": pts[frame], "file": f"frame-{frame:06}.jpg"} for frame in frames]})
        expression = "+".join(f"eq(n\\,{frame})" for frame in sorted(picks))
        _run(tools.ffmpeg, ["-v", "error", "-nostdin", "-i", str(source), "-map", f"0:{video['index']}",
                            "-an", "-vf", f"select={expression},scale=480:-2", "-fps_mode", "passthrough",
                            "-q:v", "2", str(workspace / "pick-%06d.jpg")], workspace)
        images = sorted(workspace.glob("pick-*.jpg"))
        if len(images) != len(picks) or any(image.stat().st_size == 0 for image in images):
            raise RuntimeError("Frame extraction returned an incomplete bundle")
        for image, frame in zip(images, sorted(picks)):
            shutil.move(image, bundle / f"frame-{frame:06}.jpg")
        draft = Plan.model_validate({"name": "Reference video draft", "goal": "Review the measured scene structure",
                                     "character": {"id": str(character_id), "version": character_version},
                                     "ratio": "16:9" if video["width"] >= video["height"] else "9:16",
                                     "language": "en", "profile": "structured_previs", "shots": [
                                         {"scene_id": scene["scene_id"], "recipe": "recipe.video_shot",
                                          "scene": f"Reference scene {index}", "action": "Describe the action after review",
                                          "duration": min(60, max(1, round((scene["end_us"] - scene["start_us"]) / 1e6))),
                                          "note": f"Reference {source_hash[:16]}, source "
                                                  f"{scene['start_us']}–{scene['end_us']} us. "
                                                  "Camera, lighting and style are draft defaults.",
                                          "camera": "camera.static", "light": "light.soft_window",
                                          "style": "style.natural_documentary"}
                                         for index, scene in enumerate(scenes, 1)]})
        evidence = {"schema": 1, "source_sha256": source_hash, "duration_us": duration_us,
                    "video_time_base": video["time_base"], "decoded_frame_count": len(pts), "method": method,
                    "has_audio": any(s["codec_type"] == "audio" for s in streams), "scenes": scenes}
        for name, payload in (("measurement.json", evidence), ("shotplan-draft.json", draft.model_dump(mode="json"))):
            (bundle / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        bundle.rename(target)
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg-dir", required=True, type=Path)
    parser.add_argument("--character-id", required=True, type=UUID)
    parser.add_argument("--character-version", default=1, type=int)
    options = parser.parse_args()
    located = ffmpeg.locate([options.ffmpeg_dir])
    if not located.ffmpeg or not located.ffprobe:
        parser.error("FFmpeg and FFprobe are required")
    build_draft(options.source, options.output, located, options.character_id, options.character_version)
