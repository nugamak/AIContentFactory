"""Prepare three moved OTIOZ controls from a local Daily original-audio ZIP."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import wave
from zipfile import ZipFile

import opentimelineio as otio

from factory.backend.core import ffmpeg
from factory.backend.creative.edit_timeline import export_timeline


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def materialize(bundle, project, files):
    project.mkdir()
    media = {f"media/{name}": expected for name, expected in files.items()}
    with ZipFile(bundle) as archive:
        assert sorted(archive.namelist()) == sorted(["content.otio", "version.txt", *media])
        (project / "media").mkdir()
        for name, expected in media.items():
            contents = archive.read(name)
            assert sha256(contents).hexdigest() == expected, name
            (project / name).write_bytes(contents)
        raw = archive.read("content.otio")
    (project / "as-bundled.otio").write_bytes(raw)
    timeline = otio.adapters.read_from_file(str(bundle))
    if timeline.global_start_time is None:
        timeline.global_start_time = otio.opentime.RationalTime(0, timeline.duration().rate)
    for clip in timeline.find_clips():
        ref = clip.media_reference
        assert ref.target_url in media, ref.target_url
        ref.target_url = (project / ref.target_url).as_posix()
    otio.adapters.write_to_file(timeline, str(project / "edit.otio"))
    return timeline


def prepare(bundle, root, tools):
    root.mkdir()
    inputs = root / "inputs"
    inputs.mkdir()
    with ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("audio-sources.json"))
        for name in ("receipt.json", "reference-cut.mp4"):
            (inputs / name).write_bytes(archive.read(name))
        receipt = json.loads((inputs / "receipt.json").read_bytes())
        assert manifest["schema"] == "factory.daily-audio-sources.v1" and manifest["time_domain"] == "FINAL"
        assert manifest["master_sha256"] == receipt["sha256"] == digest(inputs / "reference-cut.mp4")
        for track in manifest["tracks"]:
            name = track["file"]
            assert re.fullmatch(r"(?:narration|dialogue-[0-9]{2})\.wav", name), name
            (inputs / name).write_bytes(archive.read(name))
            assert digest(inputs / name) == track["sha256"], name
            with wave.open(str(inputs / name)) as wav:
                assert (wav.getframerate(), wav.getnframes(), wav.getnchannels()) == (
                    track["sample_rate"], track["sample_count"], track["channels"],
                )

    departure = root / "departure"
    departure.mkdir()
    reference = departure / "reference.otioz"
    export_timeline(inputs, reference, tools)
    reference_files = {}
    with ZipFile(reference) as archive:
        for name in ("picture.mp4", "mix.m4a"):
            path = inputs / name
            path.write_bytes(archive.read(f"media/{name}"))
            reference_files[name] = digest(path)
    picture_probe = ffmpeg.run(tools.ffprobe, [
        "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(inputs / "picture.mp4"),
    ])
    assert picture_probe.ok and picture_probe.stdout.strip() == "video"

    timeline = otio.adapters.read_from_file(str(reference))
    fps = receipt["fps"]
    rt = otio.opentime.RationalTime
    bounds = otio.opentime.TimeRange
    timeline.global_start_time = rt(0, fps)
    for clip in timeline.find_clips():
        clip.media_reference.target_url = (inputs / Path(clip.media_reference.target_url).name).as_uri()
    mix = timeline.tracks.pop()
    files = {"picture.mp4": reference_files["picture.mp4"]}
    for entry in manifest["tracks"]:
        name = entry["file"]
        start = rt(entry["start_us"], 1_000_000).rescaled_to(fps)
        duration = rt(entry["sample_count"], entry["sample_rate"])
        source_range = bounds(rt(0, duration.rate), duration)
        ref = otio.schema.ExternalReference(target_url=(inputs / name).as_uri(), available_range=source_range)
        audio = otio.schema.Track(name=Path(name).stem, kind=otio.schema.TrackKind.Audio)
        if start.value:
            audio.append(otio.schema.Gap(duration=start))
        audio.append(otio.schema.Clip(name=Path(name).stem, media_reference=ref, source_range=source_range))
        timeline.tracks.append(audio)
        files[name] = entry["sha256"]
    timeline.metadata["factory"]["audio_policy"] = "source_tracks_only"
    otio.adapters.write_to_file(timeline, str(departure / "sources.otioz"))

    mix.name = "Disabled program mix"
    mix.enabled = False
    timeline.tracks.append(mix)
    timeline.metadata["factory"]["audio_policy"] = "diagnostic_disabled_mix"
    otio.adapters.write_to_file(timeline, str(departure / "disabled-mix.otioz"))

    arrival = root / "arrival"
    departure.rename(arrival)
    assert not departure.exists()
    for name, expected in (("reference", reference_files), ("sources", files),
                           ("disabled-mix", {**files, "mix.m4a":reference_files["mix.m4a"]})):
        saved = arrival / f"{name}.otioz"
        project = arrival / name
        reopened = materialize(saved, project, expected)
        if name == "disabled-mix":
            assert reopened.tracks[-1].enabled is False
        if name == "sources":
            for entry, track in zip(manifest["tracks"], list(reopened.tracks)[1:], strict=True):
                clip = track[-1]
                timeline_range = track.range_of_child(clip)
                assert timeline_range.start_time.to_seconds() == entry["start_us"] / 1_000_000
                assert clip.duration().to_seconds() == entry["sample_count"] / entry["sample_rate"]
        print(f"{name} {digest(saved)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("new_run_directory", type=lambda p: Path(p).resolve())
    parser.add_argument("--ffmpeg-dir", required=True, type=Path)
    args = parser.parse_args()
    tools = ffmpeg.locate([args.ffmpeg_dir])
    assert tools and tools.ffprobe
    prepare(args.archive, args.new_run_directory, tools)
