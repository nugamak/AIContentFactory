"""Export an existing Factory reference cut with frame-accurate edit points and separate media."""

import json
import os
import re
import shutil
import tempfile
import zipfile
from collections.abc import Mapping
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path, PureWindowsPath

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file

_PICTURE = "media/picture.mp4"
_MIX = "media/mix.m4a"
_MEDIA_MANIFEST = "factory-media.json"
_SOURCE_SCHEMA = "factory.otio-media.v1"
_SHOT_SOURCE_SCHEMA = "factory.otio-media.v2"
MAX_PROJECT_MEDIA_BYTES = 256 * 1024**2
_MAX_TIMELINE_BYTES = 1024**2


class ShotMediaUnavailable(ValueError):
    """The saved picture cannot be split into exact, self-contained shots."""


def available() -> bool:
    return find_spec("opentimelineio") is not None


def _library():
    try:
        import opentimelineio as otio
    except ImportError as exc:
        raise ValueError("Install the editing extra with uv sync --extra editing.") from exc
    return otio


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


def _publish(source: Path, output: Path) -> None:
    # A concurrent export may win; publish the complete file without replacing its result.
    if os.name == "nt":
        source.rename(output)
    else:
        os.link(source, output)


def _picture_packets(source: Path, tools: ffmpeg.FFmpegTools, fps: int):
    result = ffmpeg.run(tools.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-select_streams", "v:0",
        "-show_packets", "-show_streams", "-show_data_hash", "sha256", "-show_entries",
        "stream=time_base:packet=pts,flags,data_hash", "-of", "json", str(source),
    ])
    if not result.ok:
        raise ShotMediaUnavailable("Could not verify the shot picture packets.")
    try:
        info = json.loads(result.stdout)
        time_base = Fraction(info["streams"][0]["time_base"]) * fps
        packets = [(int(packet["pts"]) * time_base, packet["data_hash"], packet["flags"].startswith("K"))
                   for packet in info["packets"]]
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ShotMediaUnavailable("Could not verify the shot picture packets.") from exc
    if not packets or any(frame.denominator != 1 or not re.fullmatch(r"SHA256:[a-f0-9]{64}", digest)
                          for frame, digest, _ in packets):
        raise ShotMediaUnavailable("The picture packets are not on the saved frame clock.")
    return packets


def _copy_shot_picture(master: Path, work: Path, receipt: dict, tools: ffmpeg.FFmpegTools) -> list[Path]:
    shots, fps = receipt["frames"], receipt["fps"]
    if len(shots) > 15:
        raise ShotMediaUnavailable("Only up to 15 saved shots can be separated.")
    original = _picture_packets(master, tools, fps)
    keyframes = {frame for frame, _, keyframe in original if keyframe}
    if any(shot["start_s"] * fps not in keyframes for shot in shots):
        raise ShotMediaUnavailable("A saved shot begins between source keyframes.")

    boundaries = ",".join(str(shot["start_s"]) for shot in shots[1:])
    split_at = (["-segment_times", boundaries] if boundaries else
                ["-segment_time", str(receipt["duration_s"] + 1)])
    args = [
        "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-f", "mov", "-i", str(master),
        "-map", "0:v:0", "-map_metadata", "-1", "-c", "copy", "-f", "segment",
        *split_at, "-reset_timestamps", "1", "-avoid_negative_ts", "disabled",
        "-segment_start_number", "1", str(work / "shot-%02d.mp4"),
    ]
    if not ffmpeg.run(tools.ffmpeg, args).ok:
        raise ShotMediaUnavailable("Could not split the picture without encoding.")
    files = sorted(work.glob("shot-*.mp4"))
    if len(files) != len(shots):
        raise ShotMediaUnavailable("The split picture does not match the saved shots.")
    for shot, path in zip(shots, files, strict=True):
        first, end = shot["start_s"] * fps, shot["end_s"] * fps
        expected = [(frame - first, digest, keyframe) for frame, digest, keyframe in original if first <= frame < end]
        if (sorted(frame for frame, _, _ in expected) != list(range(end - first)) or
                _picture_packets(path, tools, fps) != expected):
            raise ShotMediaUnavailable("A split picture differs from its saved frame range.")
    return files


def _source_tracks(otio, timeline, work, receipt, sources, pictures, *, per_shot):
    """Write original WAVs and add their sample-clock ranges to the picture-only edit."""
    expected = {}
    if receipt.get("narration"):
        expected["narration.wav"] = (0, receipt["narration"])
    for frame in receipt["frames"]:
        line = receipt.get("lines", {}).get(frame.get("scene_id"))
        if line:
            expected[f"dialogue-{frame['shot']:02d}.wav"] = (frame["start_s"] * 1_000_000, line)
    if not expected or len(sources) != len(expected) or {track["file"] for track, _ in sources} != expected.keys():
        raise ValueError("Original audio does not match the saved edition.")
    hashes = {f"media/{picture.name}": sha256_file(picture) for picture in pictures}
    rt, span = otio.opentime.RationalTime, otio.opentime.TimeRange
    for track, data in sources:
        name = track["file"]
        start_us, facts = expected[name]
        if (track["start_us"] != start_us or any(facts[key] != track[key]
                                                for key in ("sha256", "sample_rate", "sample_count", "channels"))):
            raise ValueError("Original audio does not match the saved edition.")
        path = work / name
        path.write_bytes(data)
        if sha256_file(path) != facts["sha256"]:
            raise ValueError("Original audio hash differs from the saved edition.")
        hashes["media/" + name] = facts["sha256"]
        rate = facts["sample_rate"]
        source_range = span(rt(0, rate), rt(facts["sample_count"], rate))
        audio = otio.schema.Track(name=path.stem, kind=otio.schema.TrackKind.Audio)
        if start_us:
            audio.append(otio.schema.Gap(duration=rt(start_us, 1_000_000).rescaled_to(receipt["fps"])))
        ref = otio.schema.ExternalReference(target_url=path.as_uri(), available_range=source_range)
        audio.append(otio.schema.Clip(name=path.stem, media_reference=ref, source_range=source_range))
        timeline.tracks.append(audio)
    return {"schema": _SHOT_SOURCE_SCHEMA if per_shot else _SOURCE_SCHEMA, "files": hashes}


def export_timeline(cut: Path, output: Path, tools: ffmpeg.FFmpegTools, *, audio_sources=None, per_shot=False) -> None:
    """Write a portable OTIOZ with either a continuous mix or the original WAV tracks."""
    if per_shot and audio_sources is None:
        raise ValueError("Separate shot media requires the original-audio layout.")
    otio = _library()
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
        pictures = _copy_shot_picture(master, work, receipt, tools) if per_shot else [video]
        if not per_shot:
            args = [
                "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-f", "mov", "-i", str(master),
                "-map", "0:v:0", "-map_metadata", "-1", "-c", "copy", str(video),
            ]
            if audio_sources is None:
                args += ["-map", "0:a:0", "-map_metadata", "-1", "-c", "copy", str(audio)]
            if not ffmpeg.run(tools.ffmpeg, args).ok:
                raise ValueError("Could not separate the master picture and sound.")
        full = time_range(0, duration)

        def clip(name, path, source_range, available_range):
            reference = otio.schema.ExternalReference(target_url=path.as_uri(), available_range=available_range)
            return otio.schema.Clip(name=name, media_reference=reference, source_range=source_range)

        timeline = otio.schema.Timeline(name="Factory reference cut")
        timeline.metadata["factory"] = {"master_sha256": receipt["sha256"], "schema": receipt["schema"]}
        picture = otio.schema.Track(name="Picture", kind=otio.schema.TrackKind.Video)
        if per_shot and sum(path.stat().st_size for path in pictures) + sum(
                len(data) for _, data in audio_sources) > MAX_PROJECT_MEDIA_BYTES:
            raise ValueError("Timeline media exceeds the project size limit.")
        for index, shot in enumerate(receipt["frames"]):
            label = f"Shot {shot['shot']}"
            if per_shot:
                local = time_range(0, shot["end_s"] - shot["start_s"])
                picture.append(clip(label, pictures[index], local, local))
            else:
                picture.append(clip(label, video, time_range(shot["start_s"], shot["end_s"]), full))
        timeline.tracks.append(picture)
        if audio_sources is None:
            sound = otio.schema.Track(name="Audio", kind=otio.schema.TrackKind.Audio)
            label = {"silent_aac": "Silent mix", "recorded_narration": "Narration mix", "take_dialogue_mix": "Dialogue mix"}
            sound.append(clip(label[receipt["audio"]], audio, full, full))
            timeline.tracks.append(sound)
        else:
            timeline.global_start_time = otio.opentime.RationalTime(0, fps)
            timeline.metadata["factory"]["source_media"] = _source_tracks(
                otio, timeline, work, receipt, audio_sources, pictures, per_shot=per_shot)
        project = work / "cut.otioz"
        try:
            otio.adapters.write_to_file(timeline, str(project), adapter_name="otioz")
        except otio.exceptions.OTIOError as exc:
            raise ValueError("Could not write the Factory editing project.") from exc
        _publish(project, output)


def _copy_project_media(source, destination, remaining: int) -> int:
    while chunk := source.read(min(1024**2, remaining + 1)):
        if len(chunk) > remaining:
            raise ValueError("Timeline media exceeds the project size limit.")
        destination.write(chunk)
        remaining -= len(chunk)
    return remaining


def _source_manifest(manifest):
    if not isinstance(manifest, Mapping) or manifest.get("schema") not in (_SOURCE_SCHEMA, _SHOT_SOURCE_SCHEMA):
        raise ValueError("Expected a Factory original-audio media manifest.")
    files = manifest.get("files")
    if (not isinstance(files, Mapping) or
            any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in files.values())):
        raise ValueError("Invalid Factory original-audio media manifest.")
    audio = {key for key in files if re.fullmatch(r"media/(?:narration|dialogue-(?:0[1-9]|1[0-5]))\.wav", key)}
    pictures = set(files) - audio
    if not 1 <= len(audio) <= 16:
        raise ValueError("Invalid Factory original-audio media manifest.")
    if manifest["schema"] == _SHOT_SOURCE_SCHEMA:
        if not 1 <= len(pictures) <= 15 or pictures != {f"media/shot-{n:02d}.mp4" for n in range(1, len(pictures) + 1)}:
            raise ValueError("Invalid Factory shot media manifest.")
    elif pictures != {_PICTURE}:
        raise ValueError("Invalid Factory original-audio media manifest.")
    return {"schema": manifest["schema"], "files": dict(files)}


def _read_timeline(otio, raw):
    try:
        timeline = otio.adapters.read_from_string(raw.decode("utf-8"), "otio_json")
    except (UnicodeError, otio.exceptions.OTIOError) as exc:
        raise ValueError("Invalid OTIO timeline.") from exc
    if not isinstance(timeline, otio.schema.Timeline):
        raise ValueError("Expected an OTIO timeline.")
    return timeline


def _relink(otio, timeline, directory, media, *, from_archive):
    found = set()
    for clip in timeline.find_clips():
        ref = clip.media_reference
        if not isinstance(ref, otio.schema.ExternalReference) or len(clip.media_references()) != 1:
            raise ValueError("Unexpected media reference in the Factory timeline.")
        # Editor exports can retain absolute paths from either platform. Use only their
        # basenames as keys and always take bytes from verified sibling media.
        key = ref.target_url if from_archive else "media/" + PureWindowsPath(ref.target_url).name
        if key not in media:
            raise ValueError("Unexpected media reference in the Factory timeline.")
        found.add(key)
        ref.target_url = (directory / key).as_posix()
    if not found or (from_archive and found != media):
        raise ValueError("The timeline does not reference its bundled media.")
    return found


def _publish_project(stage: Path, output: Path) -> None:
    output.mkdir()
    try:
        stage.rename(output / "project")
    except OSError:
        output.rmdir()
        raise


def unpack_timeline(bundle: Path, output: Path) -> Path:
    """Prepare a Factory OTIO project with paths the local desktop editor can open."""
    otio = _library()
    output = output.resolve()
    if output.exists():
        raise ValueError("Choose a new directory for the extracted project.")
    final = output / "project"
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "project"
        (stage/"media").mkdir(parents=True)
        try:
            with zipfile.ZipFile(bundle) as archive:
                members = archive.namelist()
                if len(set(members)) != len(members) or not {"version.txt", "content.otio"} <= set(members):
                    raise ValueError("Invalid Factory OTIOZ entries.")
                if archive.getinfo("version.txt").file_size > 32 or archive.read("version.txt").strip() != b"1.0.0":
                    raise ValueError("Unsupported OTIOZ version.")
                if archive.getinfo("content.otio").file_size > _MAX_TIMELINE_BYTES:
                    raise ValueError("Timeline exceeds the Factory receipt limit.")
                timeline = _read_timeline(otio, archive.read("content.otio"))
                metadata = timeline.metadata.get("factory")
                if not isinstance(metadata, Mapping) or metadata.get("schema") != "factory.reference-cut.v1":
                    raise ValueError("Expected a Factory reference-cut timeline.")
                manifest = _source_manifest(metadata["source_media"]) if "source_media" in metadata else None
                media = set(manifest["files"]) if manifest else {_PICTURE, _MIX}
                if set(members) != {"version.txt", "content.otio", *media}:
                    raise ValueError("Unexpected media members in the Factory OTIOZ.")
                if sum(archive.getinfo(name).file_size for name in media) > MAX_PROJECT_MEDIA_BYTES:
                    raise ValueError("Timeline media exceeds the project size limit.")
                _relink(otio, timeline, final, media, from_archive=True)
                if timeline.global_start_time is None:
                    timeline.global_start_time = otio.opentime.RationalTime(0, timeline.duration().rate)
                remaining = MAX_PROJECT_MEDIA_BYTES
                for name in sorted(media):
                    with archive.open(name) as src, (stage/name).open("xb") as dst:
                        remaining = _copy_project_media(src, dst, remaining)
                    if manifest and sha256_file(stage / name) != manifest["files"][name]:
                        raise ValueError("Bundled media differs from its manifest.")
                if manifest:
                    (stage / _MEDIA_MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        except (zipfile.BadZipFile, otio.exceptions.OTIOError) as exc:
            raise ValueError("Invalid or damaged OTIOZ archive.") from exc
        otio.adapters.write_to_file(timeline, str(stage/"edit.otio"), "otio_json")
        _publish_project(stage, output)
    return final / "edit.otio"


def _project_manifest(directory: Path) -> dict:
    with (directory / _MEDIA_MANIFEST).open("rb") as stream:
        raw = stream.read(_MAX_TIMELINE_BYTES + 1)
    if len(raw) > _MAX_TIMELINE_BYTES:
        raise ValueError("Factory media manifest exceeds 1 MiB.")
    return _source_manifest(json.loads(raw))


def _verify_files(directory: Path, files: dict[str, str]) -> None:
    remaining = MAX_PROJECT_MEDIA_BYTES
    for key in sorted(files):
        path = directory / key
        if path.resolve(strict=True).parent != directory / "media" or not path.is_file():
            raise ValueError("The timeline media must be inside the moved project's media directory.")
        remaining -= path.stat().st_size
        if remaining < 0 or sha256_file(path) != files[key]:
            raise ValueError("Moved media differs from its manifest or exceeds the project size limit.")


def _video_profile(path: Path, tools: ffmpeg.FFmpegTools) -> str:
    if not tools.ffprobe or path.suffix.lower() != ".mp4" or not path.is_file():
        raise ValueError("A local MP4 and configured ffprobe are required.")
    result = ffmpeg.run(tools.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-select_streams", "v",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,sample_aspect_ratio,field_order"
        ":stream_side_data=rotation", "-of", "json", str(path.resolve(strict=True)),
    ])
    if not result.ok:
        raise ValueError(f"Cannot probe the video profile of {path.name}.")
    try:
        video, = json.loads(result.stdout)["streams"]
        width, height = int(video["width"]), int(video["height"])
        fps = Fraction(video["r_frame_rate"])
        if (min(width, height, fps) <= 0 or Fraction(video["avg_frame_rate"]) != fps
                or video.get("sample_aspect_ratio") != "1:1" or video.get("field_order") != "progressive"
                or any(item.get("rotation", 0) for item in video.get("side_data_list", []))):
            raise ValueError
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Expected one unrotated progressive square-pixel video with matching frame rates in {path.name}.") from exc
    return f"{width}x{height} at {fps} fps (progressive, square pixels)"


class ProfileMismatch(ValueError):
    def __init__(self, expected: str, actual: str):
        self.expected, self.actual = expected, actual
        super().__init__(f"Profile mismatch. Expected {expected}, rendered {actual}. Check project and export settings.")


def check_timeline_profile(project: Path, tools: ffmpeg.FFmpegTools, render: Path | None = None) -> str:
    """Compare the verified picture files of a Daily handoff with an optional editor export."""
    directory = project.resolve(strict=True)
    files = _project_manifest(directory)["files"]
    _verify_files(directory, files)
    profiles = {_video_profile(directory / key, tools) for key in files if key.endswith(".mp4")}
    if len(profiles) != 1:
        raise ValueError("The bundled pictures do not share a single video profile.")
    expected = profiles.pop()
    if render is not None:
        actual = _video_profile(render, tools)
        if actual != expected:
            raise ProfileMismatch(expected, actual)
    return expected


def _moved_timeline(source: Path, destination: Path, *, include_all: bool):
    otio = _library()
    if source.suffix.lower() != ".otio":
        raise ValueError("Select an .otio input.")
    directory = source.resolve(strict=True).parent
    manifest = _project_manifest(directory)
    files = manifest["files"]
    with source.open("rb") as stream:
        raw = stream.read(_MAX_TIMELINE_BYTES + 1)
    if len(raw) > _MAX_TIMELINE_BYTES:
        raise ValueError("Timeline exceeds 1 MiB.")
    timeline = _read_timeline(otio, raw)
    found = _relink(otio, timeline, destination, files.keys(), from_archive=False)
    _verify_files(directory, files if include_all else {key: files[key] for key in found})
    return timeline, manifest


def copy_timeline(source: Path, output: Path) -> Path:
    """Keep the original project. Publish only verified files and the selected edit."""
    otio = _library()
    directory = source.resolve(strict=True).parent
    output = output.parent.resolve(strict=True) / output.name
    if output.exists() or output.is_symlink() or output.is_relative_to(directory / "media"):
        raise ValueError("Select a new folder outside the source media.")
    final = output / "project"
    timeline, manifest = _moved_timeline(source, final, include_all=True)
    files = manifest["files"]
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "project"
        (stage / "media").mkdir(parents=True)
        remaining = MAX_PROJECT_MEDIA_BYTES
        for key in sorted(files):
            with (directory / key).open("rb") as src, (stage / key).open("xb") as dst:
                remaining = _copy_project_media(src, dst, remaining)
        _verify_files(stage, files)
        (stage / _MEDIA_MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        otio.adapters.write_to_file(timeline, str(stage / "edit.otio"), adapter_name="otio_json")
        _publish_project(stage, output)
    return final / "edit.otio"


def relink_timeline(source: Path, output: Path) -> None:
    """Write a new OTIO file using the moved project's verified media."""
    otio = _library()
    if output.suffix.lower() != ".otio" or output.exists():
        raise ValueError("Select an .otio input and a new .otio output.")
    timeline, _ = _moved_timeline(source, source.resolve(strict=True).parent, include_all=False)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        pending = Path(temp) / "edit.otio"
        otio.adapters.write_to_file(timeline, str(pending), adapter_name="otio_json")
        _publish(pending, output)
