"""Verify moved project audio, the editor's mute control and the rendered MP4."""

import argparse
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
import wave


RATE = 48_000
WINDOWS = {"narration": (1.0, 2.0), "old_dialogue_only": (5.2, 5.8),
           "overlap_of_positions": (6.2, 6.8), "new_dialogue_only": (7.2, 7.8), "tail": (10.0, 11.0)}


def decode_wav(path):
    with wave.open(str(path)) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (RATE, 2, 2)
        assert 15 * RATE <= wav.getnframes() < 15 * RATE + RATE // 24
        return wav.readframes(wav.getnframes())


def levels(data):
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    result = {}
    for label, (start, end) in WINDOWS.items():
        frame_range = samples[int(start * RATE) * 2:int(end * RATE) * 2]
        pair = []
        for channel in range(2):
            part = frame_range[channel::2]
            mean_square = sum(sample * sample for sample in part) / (len(part) * 32768**2)
            pair.append(round(10 * math.log10(mean_square), 3) if mean_square else None)
        result[label] = pair
    return result


def difference(a, b):
    a, b = array("h", a), array("h", b)
    return max(abs(x-y) for x, y in zip(a, b, strict=True))


def measure(root, ffmpeg, archive_sha256):
    original = root / "arrival"
    moved = root / "reopened" / "project"
    roundtrip = root / "editor-arrival"
    paths = {
        "reference": original / "reference" / "reference.wav",
        "source_tracks": moved / "sources.wav",
        "muted_mix_control": original / "disabled-mix" / "disabled-mix.wav",
        "active_mix_control": original / "disabled-mix" / "forced-double.wav",
        "edit_before_move": moved / "edited-before-move.wav",
        "edit_after_move": moved / "edited-after-move.wav",
        "edited_otioz_reimport": roundtrip / "project" / "roundtrip.wav",
    }
    pcm = {key: decode_wav(path) for key, path in paths.items()}
    assert pcm["edit_before_move"] == pcm["edit_after_move"]
    assert pcm["edited_otioz_reimport"] == pcm["edit_after_move"]
    delta = difference(pcm["source_tracks"], pcm["muted_mix_control"])
    assert delta <= 1, delta
    raw = json.loads((moved / "raw-relative.json").read_bytes())
    disabled = json.loads((original / "disabled-mix" / "editor.json").read_bytes())
    assert not raw["resolved"] and any(c["name"] == "Disabled program mix" and c["muted"] for c in disabled["channels"])
    imported = json.loads((moved / "editor.json").read_bytes())
    reopened = json.loads((moved / "reopened.json").read_bytes())
    assert imported["edited"] == reopened["strips"]
    assert json.loads((roundtrip / "project" / "editor.json").read_bytes())["initial"] == reopened["strips"]

    video = moved / "edited-after-move.mp4"
    probe = json.loads(subprocess.check_output([
        str(ffmpeg.with_name("ffprobe" + ffmpeg.suffix)), "-v", "error", "-count_frames",
        "-show_entries", "stream=codec_type,avg_frame_rate,nb_read_frames,duration,sample_rate,channels",
        "-of", "json", str(video),
    ]))["streams"]
    visual, audio = probe
    assert visual["codec_type"] == "video" and visual["avg_frame_rate"] == "24/1"
    assert int(visual["nb_read_frames"]) == 360 and float(visual["duration"]) == 15
    assert audio["codec_type"] == "audio" and int(audio["sample_rate"]) == RATE and audio["channels"] == 2
    assert abs(float(audio["duration"]) - 15) <= 1/24
    pcm["encoded_mp4"] = subprocess.check_output([
        str(ffmpeg), "-v", "error", "-i", str(video), "-map", "0:a:0", "-f", "s16le", "-",
    ])
    loudness = {key: levels(value) for key, value in pcm.items()}
    baseline = loudness["source_tracks"]
    assert abs(baseline["narration"][0] - baseline["narration"][1] - 12) < 0.2
    rises = [loudness["active_mix_control"][window][0] - baseline[window][0]
             for window in ("narration", "old_dialogue_only")]
    assert all(rise > 2.0 for rise in rises), rises
    for key in ("edit_after_move", "encoded_mp4"):
        row = loudness[key]
        assert all(x is None or x < -65 for name in ("old_dialogue_only", "tail") for x in row[name])
        assert all(abs(row[name][0] - baseline[comparison][0]) < 0.7
                   for name, comparison in (("narration", "narration"), ("new_dialogue_only", "old_dialogue_only")))

    return {"editor": reopened["editor"], "build": reopened["build"], "fps": reopened["fps"],
            "raw_relative_files_resolved": raw["resolved"], "disabled_mix_muted_by_channel": True,
            "input_archive_sha256": archive_sha256, "wav_frames_per_channel": len(pcm["edit_after_move"]) // 4,
            "otioz_sha256": {p.stem: sha256(p.read_bytes()).hexdigest() for p in sorted(original.glob("*.otioz"))},
            "edited_otioz": json.loads((roundtrip / "repacked.json").read_bytes()),
            "native_strips_before": imported["initial"], "native_strips_after_move": reopened["strips"],
            "pcm_sha256": {key: sha256(value).hexdigest() for key, value in pcm.items()},
            "muted_mix_max_pcm_difference_in_s16_units": delta, "windows_seconds": WINDOWS,
            "channel_rms_dbfs": loudness,
            "active_mix_level_rise_db": dict(zip(("narration", "dialogue"), map(lambda rise: round(rise, 3), rises))),
            "video_streams": probe, "mp4_sha256": sha256(video.read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--archive-sha256", required=True)
    args = parser.parse_args()
    result = measure(args.run_directory, args.ffmpeg, args.archive_sha256)
    encoded = json.dumps(result, indent=2) + "\n"
    (args.run_directory / "measurements.json").write_text(encoded, encoding="utf-8")
    print(encoded, end="")
