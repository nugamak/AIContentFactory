"""Export an existing Factory reference cut with frame-accurate edit points and separate media."""

import json
import os
import shutil
import tempfile
import zipfile
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file


def _read_receipt(cut: Path) -> dict:
    with (cut / "receipt.json").open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Reference cut receipt exceeds 1 MiB.")
    receipt = json.loads(raw)
    if not isinstance(receipt, dict) or receipt.get("schema") != "factory.reference-cut.v1":
        raise ValueError("Expected a Factory reference-cut v1 receipt.")
    if receipt.get("output") != "reference-cut.mp4" or receipt.get("audio") not in {"silent_aac", "recorded_narration", "take_dialogue_mix"}:
        raise ValueError("Unrecognized reference cut media.")
    if type(receipt.get("fps")) is not int or receipt["fps"] <= 0 or type(receipt.get("duration_s")) is not int:
        raise ValueError("Invalid reference cut clock.")
    shots = receipt.get("frames")
    if not isinstance(shots, list) or not shots:
        raise ValueError("The receipt has no shot list.")
    end = 0
    for number, shot in enumerate(shots, 1):
        if not isinstance(shot, dict) or any(type(shot.get(k)) is not int for k in ("shot", "start_s", "end_s")):
            raise ValueError("Invalid shot in reference cut receipt.")
        if shot["shot"] != number or shot["start_s"] != end or shot["end_s"] <= end:
            raise ValueError("Reference shots must be ordered and contiguous.")
        end = shot["end_s"]
    if end != receipt["duration_s"]:
        raise ValueError("Shots do not cover the reference cut duration.")
    return receipt


def _check_media(master: Path, receipt: dict, tools: ffmpeg.FFmpegTools) -> None:
    if sha256_file(master) != receipt.get("sha256"):
        raise ValueError("Master SHA-256 differs from the reference cut receipt.")
    result = ffmpeg.run(tools.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-count_frames", "-show_entries",
        "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,nb_read_frames,start_time,duration",
        "-of", "json", str(master),
    ])
    if not result.ok:
        raise ValueError("Could not read the master streams.")
    streams = json.loads(result.stdout)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    fps, duration = receipt["fps"], receipt["duration_s"]
    if (len(streams) != 2 or not audio or not video
            or [video.get("width"), video.get("height")] != receipt.get("dimensions")
            or any(Fraction(video[k]) != fps for k in ("avg_frame_rate", "r_frame_rate"))
            or int(video["nb_read_frames"]) != duration * fps
            or Fraction(video["duration"]) != duration
            or any(Fraction(s["start_time"]) != 0 for s in (audio, video))
            or abs(Fraction(audio["duration"]) - duration) >= Fraction(1, fps)):
        raise ValueError("Master streams disagree with the receipt clock or dimensions.")


def export_timeline(cut: Path, output: Path, tools: ffmpeg.FFmpegTools) -> None:
    """Write a portable OTIOZ with flattened picture takes and a continuous mix."""
    try:
        import opentimelineio as otio
    except ImportError as exc:
        raise ValueError("Install the editing extra with uv sync --extra editing.") from exc
    if output.suffix.lower() != ".otioz" or output.exists():
        raise ValueError("Choose a new .otioz file.")
    receipt = _read_receipt(cut)
    fps, duration = receipt["fps"], receipt["duration_s"]

    def time_range(start, end):
        return otio.opentime.TimeRange(otio.opentime.RationalTime(start * fps, fps),
                                       otio.opentime.RationalTime((end - start) * fps, fps))

    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp).resolve()
        master = work / "source.mp4"
        shutil.copyfile(cut / "reference-cut.mp4", master)
        _check_media(master, receipt, tools)
        video, audio = work / "picture.mp4", work / "mix.m4a"
        result = ffmpeg.run(tools.ffmpeg, [
            "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-f", "mov", "-i", str(master),
            "-map", "0:v:0", "-map_metadata", "-1", "-c", "copy", str(video),
            "-map", "0:a:0", "-map_metadata", "-1", "-c", "copy", str(audio),
        ])
        if not result.ok:
            raise ValueError("Could not separate the master picture and sound.")
        full = time_range(0, duration)

        def clip(name, path, source_range):
            reference = otio.schema.ExternalReference(target_url=path.as_uri(), available_range=full)
            return otio.schema.Clip(name=name, media_reference=reference, source_range=source_range)

        timeline = otio.schema.Timeline(name="Factory reference cut")
        timeline.metadata["factory"] = {"master_sha256": receipt["sha256"], "schema": receipt["schema"]}
        picture = otio.schema.Track(name="Picture", kind=otio.schema.TrackKind.Video)
        for shot in receipt["frames"]:
            picture.append(clip(f"Shot {shot['shot']}", video, time_range(shot["start_s"], shot["end_s"])))
        sound = otio.schema.Track(name="Audio", kind=otio.schema.TrackKind.Audio)
        label = {"silent_aac": "Silent mix", "recorded_narration": "Narration mix", "take_dialogue_mix": "Dialogue mix"}
        sound.append(clip(label[receipt["audio"]], audio, full))
        timeline.tracks.extend([picture, sound])
        project = work / "cut.otioz"
        otio.adapters.write_to_file(timeline, str(project), adapter_name="otioz")
        # A concurrent export may win; publish the complete file without replacing its result.
        if os.name == "nt":
            project.rename(output)
        else:
            os.link(project, output)


# Daily reference cuts are short flattened edits. Bound the total expanded picture and mix.
MAX_PROJECT_MEDIA_BYTES = 256 * 1024**2


def _copy_project_media(source, destination, remaining: int) -> int:
    while chunk := source.read(min(1024**2, remaining + 1)):
        if len(chunk) > remaining:
            raise ValueError("Timeline media exceeds the project size limit.")
        destination.write(chunk)
        remaining -= len(chunk)
    return remaining


def unpack_timeline(bundle: Path, output: Path) -> Path:
    """Prepare a Factory OTIO project with paths the local desktop editor can open."""
    try:
        import opentimelineio as otio
    except ImportError as exc:
        raise ValueError("Install the editing extra with uv sync --extra editing.") from exc
    output = output.resolve()
    if output.exists():
        raise ValueError("Choose a new directory for the extracted project.")
    media = {"media/picture.mp4", "media/mix.m4a"}
    final = output / "project"
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "project"
        (stage/"media").mkdir(parents=True)
        try:
            with zipfile.ZipFile(bundle) as archive:
                members = archive.namelist()
                if len(members) != 4 or set(members) != {"version.txt", "content.otio", *media}:
                    raise ValueError("Expected the two media files and timeline of a Factory OTIOZ.")
                if sum(archive.getinfo(name).file_size for name in media) > MAX_PROJECT_MEDIA_BYTES:
                    raise ValueError("Timeline media exceeds the project size limit.")
                if archive.getinfo("version.txt").file_size > 32 or archive.read("version.txt").strip() != b"1.0.0":
                    raise ValueError("Unsupported OTIOZ version.")
                if archive.getinfo("content.otio").file_size > 1024*1024:
                    raise ValueError("Timeline exceeds the Factory receipt limit.")
                timeline = otio.adapters.read_from_string(archive.read("content.otio").decode("utf-8"), "otio_json")
                metadata = timeline.metadata.get("factory") if isinstance(timeline, otio.schema.Timeline) else None
                if not isinstance(metadata, Mapping) or metadata.get("schema") != "factory.reference-cut.v1":
                    raise ValueError("Expected a Factory reference-cut timeline.")
                found = set()
                for clip in timeline.find_clips():
                    ref = clip.media_reference
                    if (not isinstance(ref, otio.schema.ExternalReference) or ref.target_url not in media
                            or len(clip.media_references()) != 1):
                        raise ValueError("Unexpected media reference in the Factory timeline.")
                    found.add(ref.target_url)
                    ref.target_url = (final / ref.target_url).as_posix()
                if found != media:
                    raise ValueError("Both picture and mix are required.")
                if timeline.global_start_time is None:
                    timeline.global_start_time = otio.opentime.RationalTime(0, timeline.duration().rate)
                remaining = MAX_PROJECT_MEDIA_BYTES
                for name in sorted(media):
                    with archive.open(name) as src, (stage/name).open("xb") as dst:
                        remaining = _copy_project_media(src, dst, remaining)
        except (zipfile.BadZipFile, otio.exceptions.OTIOError) as exc:
            raise ValueError("Invalid or damaged OTIOZ archive.") from exc
        otio.adapters.write_to_file(timeline, str(stage/"edit.otio"), "otio_json")
        output.mkdir()
        try:
            stage.rename(final)
        except OSError:
            output.rmdir()
            raise
    return final / "edit.otio"
