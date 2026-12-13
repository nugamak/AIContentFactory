"""Standalone reference-video evidence export using Factory's local analyzer."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, UUID, uuid5

from factory.backend.core import ffmpeg
from factory.backend.creative.contracts import Plan
from factory.backend.creative.reference_video import measure


def build_draft(source: Path, target: Path, tools: ffmpeg.FFmpegTools, character_id: UUID,
                character_version: int = 1) -> dict:
    source, target = source.resolve(strict=True), target.resolve()
    if target.exists() or not target.parent.is_dir():
        raise ValueError("Choose a new output directory under an existing parent")
    if not source.is_file() or source.stat().st_size > 256 * 1024**2:
        raise ValueError("The evidence export accepts a local file up to 256 MiB")
    with source.open("rb") as media:
        source_hash = hashlib.file_digest(media, "sha256").hexdigest()

    with TemporaryDirectory(prefix="reference-probe-", dir=target.parent) as temp:
        workspace = Path(temp)
        bundle = workspace / "bundle"
        bundle.mkdir()
        measured, images = measure(source, tools, workspace, include_cut_neighbors=False)
        frames = {row["ordinal"]: {**row, "file": f"frame-{row['ordinal']:06}.jpg"} for row in measured["frames"]}
        for ordinal, image in images.items():
            image.rename(bundle / frames[ordinal]["file"])
        edges = [0, *measured["suggested_cuts"], measured["decoded_frame_count"]]
        scenes = []
        shots = []
        for index, (first, end) in enumerate(zip(edges, edges[1:]), 1):
            scene_id = str(uuid5(NAMESPACE_URL, f"{source_hash}:{first}"))
            start_us = frames[first]["source_us"]
            end_us = frames[end]["source_us"] if end in frames else measured["duration_us"]
            scenes.append({"scene_id": scene_id, "start_frame": first, "end_frame_exclusive": end,
                           "start_us": start_us, "end_us": end_us,
                           "frames": [frame for ordinal, frame in frames.items() if first <= ordinal < end]})
            shots.append({"scene_id": scene_id, "recipe": "recipe.video_shot",
                          "scene": f"Reference scene {index}", "action": "Describe the action after review",
                          "duration": min(60, max(1, round((end_us - start_us) / 1e6))),
                          "note": f"Reference {source_hash[:16]}, source {start_us}–{end_us} us. "
                                  "Camera, lighting and style are draft defaults.",
                          "camera": "camera.static", "light": "light.soft_window", "style": "style.natural_documentary"})
        draft = Plan.model_validate({"name": "Reference video draft", "goal": "Review the measured scene structure",
                                     "character": {"id": str(character_id), "version": character_version},
                                     "ratio": measured["ratio"], "language": "en", "profile": "structured_previs",
                                     "shots": shots})
        evidence = {key: measured[key] for key in ("duration_us", "video_time_base", "decoded_frame_count",
                                                   "method", "has_audio")}
        evidence.update(schema=1, source_sha256=source_hash, scenes=scenes)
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
    if not located or not located.ffmpeg or not located.ffprobe:
        parser.error("FFmpeg and FFprobe are required")
    build_draft(options.source, options.output, located, options.character_id, options.character_version)
