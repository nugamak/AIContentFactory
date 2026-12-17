"""Audit only the owned Daily fixture produced by placement_trial. Requires an existing NumPy."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess

import numpy as np

from placement_trial import identity


def verify(ok, reason):
    if not ok:
        raise ValueError(reason)


def db(value):
    return round(20 * np.log10(max(1e-8, float(value))), 3)


def media(path, seconds, ffprobe):
    info = json.loads(subprocess.check_output([ffprobe, "-v", "error", "-f", "mov", "-show_streams",
                                              "-show_packets", "-show_entries",
                                              "packet=stream_index,pts,duration", "-of", "json", path], timeout=30))
    v, a = info["streams"]
    verify((v["codec_type"], a["codec_type"], v["width"], v["height"], a["sample_rate"], a["channels"]) ==
           ("video", "audio", 1080, 1920, "48000", 2), "Wrong track order, count, size or channel layout")
    verify(v["color_space"] == "bt709" and Fraction(v["r_frame_rate"]) == 30, "Unexpected video profile")
    video, audio = [[p for p in info["packets"] if p["stream_index"] == s] for s in (0, 1)]
    verify(sorted(Fraction(v["time_base"]) * p["pts"] for p in video) ==
           [Fraction(i, 30) for i in range(30 * seconds)], "Missing or shifted picture")
    verify(all(p["pts"] + p["duration"] == q["pts"] for p, q in zip(audio, audio[1:])), "AAC gap")
    verify(all(Fraction(s["start_time"]) == 0 and Fraction(s["duration"]) == seconds for s in (v, a)),
           "Shifted or shortened stream")
    end = audio[-1]["pts"] + audio[-1]["duration"]
    verify(Fraction(a["time_base"]) * end == seconds, "Audio end mismatch")
    return dict(frames=len(video), audio_packets=len(audio), aac_first_pts=audio[0]["pts"],
                audio_end_pts=end, time_base=a["time_base"], duration=seconds)


def decode(path, seconds, ffmpeg):
    command = [ffmpeg, "-nostdin", "-v", "error", "-threads", "2", "-f", "mov", "-i", path]
    data = subprocess.check_output(command + ["-an", "-vf", "scale=144:256:flags=area,format=gray",
                                               "-f", "rawvideo", "-"], timeout=150)
    frames = np.frombuffer(data, np.uint8).reshape((30 * seconds, 256, 144)).astype(np.int16)
    data = subprocess.check_output(command + ["-vn", "-f", "f32le", "-"], timeout=60)
    # FFmpeg honors MP4 priming. Drop only the final AAC access unit padding beyond the edit list.
    samples = np.frombuffer(data, "<f4").reshape((-1, 2))
    verify(0 <= len(samples) - seconds * 48000 < 1024, "Unexpected amount of AAC padding")
    return frames, samples[:seconds * 48000]


def volume(path, ffmpeg):
    run = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-nostdin", "-threads", "2", "-f", "mov",
                          "-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                         check=True, capture_output=True, timeout=60)
    tail = run.stderr.decode("utf8", errors="replace").rsplit("Summary:", 1)[-1]
    return {key: float(re.search(pattern, tail)[1]) for key, pattern in
            [("lufs", r"I:\s+(-?[\d.]+) LUFS"), ("true_peak", r"Peak:\s+(-?[\d.]+) dBFS")]}


def similarity(a, b):
    # Full-scene lag, not a single convenient syllable. No alignment correction before measuring error.
    x = a.mean(axis=1).astype("float64")
    y = b.mean(axis=1).astype("float64")
    size = 1 << (len(x) * 2 - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(y, size).conj(), size)
    lag = int(np.argmax(corr))
    error = float(np.sum((a - b) ** 2))
    ener = float(np.sum(a ** 2))
    verify(ener > 0, "Expected audible fixture")
    return {"lag_samples": lag if lag <= size // 2 else lag - size,
            "snr_db": round(float(10 * np.log10(ener / max(1e-12, error))), 2)}


def analyze(master, folder, ffmpeg, ffprobe):
    hashes = json.loads((folder / "inputs.json").read_text("utf8"))
    verify(identity(master) == hashes["master"], "Different input master")
    original = {**media(master, 15, ffprobe), **volume(master, ffmpeg)}
    frames, samples = decode(master, 15, ffmpeg)
    guard = db(np.abs(samples[235200:244800]).max())
    verify(guard < -48, "5 s is not in the known quiet interval")
    spot = folder / "spot.mov"
    verify(identity(spot) == hashes["spot"], "Different ad")
    card, sound = decode(spot, 2, ffmpeg)
    report = {"master": original, "guard_peak_dbfs": guard, "spot": volume(spot, ffmpeg)}
    for name in ("silent", "stereo", "end"):
        path = folder / (name + ".mp4")
        verify(hashes[name] == identity(path), "Unexpected output hash")
        case = report[name] = {**media(path, 17, ffprobe), **volume(path, ffmpeg)}
        visual, pcm = decode(path, 17, ffmpeg)
        sec = 15 if name == "end" else 5
        f, s = sec * 30, sec * 48000
        expected = np.concatenate((frames[:f], card, frames[f:]))
        delta = np.abs(visual - expected)
        case["max_frame_mae"] = round(float(delta.mean(axis=(1, 2)).max()), 3)
        case["max_caption_band_mae"] = round(float(delta[:, 191:236].mean(axis=(1, 2)).max()), 3)
        case["seam_mae"] = {str(i): round(float(delta[i].mean()), 3)
                            for i in (f - 1, f, f + 59, f + 60) if i < len(visual)}
        case["seam_step_dbfs"] = [db(np.max(np.abs(np.diff(pcm[i-240:i+240], axis=0))))
                                  for i in (s, s + 96000) if i < len(pcm)]
        restored = np.concatenate((pcm[:s], pcm[s+96000:]))
        case["lines"] = [similarity(x, y) for x, y in zip(np.split(samples, 3), np.split(restored, 3))]
        inside = pcm[s:s+96000]
        case["ad_max_dbfs"] = db(np.max(np.abs(inside)))
        if name == "stereo":
            case["channels_hz"] = [int(np.argmax(np.abs(np.fft.rfft(x))) / 2) for x in inside.T]
            verify(case["channels_hz"] == [440, 550], "Collapsed or swapped ad audio")
        else:
            verify(case["ad_max_dbfs"] < -60, "Sound leaked into the silent insert")
    return report


def issues(report):
    for name in ("silent", "stereo", "end"):
        row = report[name]
        if row["max_frame_mae"] > 3 or row["max_caption_band_mae"] > 3:
            yield name + ": picture or subtitle strip"
        if row["true_peak"] >= 0 or abs(row["lufs"] - report["master"]["lufs"]) > 2:
            yield name + ": check level"
        if max(row["seam_step_dbfs"]) > -40:
            yield name + ": inspect splice"
        if any(abs(x["lag_samples"]) > 1 or x["snr_db"] < 20 for x in row["lines"]):
            yield name + ": check speech"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("master", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--ffprobe", default="ffprobe")
    args = p.parse_args()
    evidence = analyze(args.master.resolve(strict=True), args.folder.resolve(strict=True), args.ffmpeg, args.ffprobe)
    findings = list(issues(evidence))
    print(json.dumps({**evidence, "inspect": findings}, indent=2))
    raise SystemExit(1 if findings else 0)
