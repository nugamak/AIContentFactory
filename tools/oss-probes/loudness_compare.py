"""Compare pyloudnorm and FFmpeg on the same mono/stereo PCM from short local masters."""
import argparse
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import re
import subprocess

import numpy as np
import pyloudnorm as pyln


RATE = 48000


def finite(value):
    number = float(value)
    return round(number, 3) if math.isfinite(number) else None


def measure(ffmpeg, samples):
    channels = samples.shape[1]
    pcm = np.ascontiguousarray(samples, dtype="<f4")
    raw = pcm.tobytes()

    def ffmpeg_meter(filters):
        run = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(RATE),
             "-ac", str(channels), "-i", "pipe:0", "-af", filters, "-f", "null", "-"],
            input=raw, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=90,
        )
        return run.stderr.decode(errors="replace")

    log = ffmpeg_meter("loudnorm=I=-14:TP=-1:LRA=7:print_format=json")
    stats = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    summary = ffmpeg_meter("ebur128=peak=true:framelog=verbose").rsplit("Summary:", 1)[-1]
    integrated = re.search(r"Integrated loudness:\s+I:\s*([-\d.]+) LUFS", summary)
    if integrated is None:
        raise ValueError("Missing FFmpeg ebur128 summary")
    meters = {}
    for bank in ("K-weighting", "DeMan"):
        with np.errstate(divide="ignore", invalid="ignore"):
            loudness = pyln.Meter(RATE, filter_class=bank).integrated_loudness(pcm.astype(np.float64))
        meters[bank] = finite(loudness)
    return {
        "channels": channels, "samples_per_channel": len(pcm),
        "pcm_f32le_sha256": hashlib.sha256(raw).hexdigest(),
        "loudnorm_input_lufs": finite(stats["input_i"]),
        "loudnorm_input_true_peak_dbtp": finite(stats["input_tp"]),
        "ebur128_summary_lufs": float(integrated[1]), "pyloudnorm_lufs": meters,
    }


def decode(ffmpeg, ffprobe, path):
    meta = subprocess.check_output(
        [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=channels", "-of", "json", path], timeout=30,
    )
    streams = json.loads(meta)["streams"]
    if len(streams) != 1 or streams[0]["channels"] not in (1, 2):
        raise ValueError(f"Expected a mono or stereo audio stream in {path}")
    channels = streams[0]["channels"]
    signal = subprocess.check_output(
        [ffmpeg, "-v", "error", "-i", path, "-map", "0:a:0", "-vn",
         "-ar", str(RATE), "-c:a", "pcm_f32le", "-f", "f32le", "-"], timeout=90,
    )
    return np.frombuffer(signal, dtype="<f4").reshape(-1, channels)


def verify_controls(checks):
    for meter, read, silence, tolerance in (
        ("K-weighting", lambda r: r["pyloudnorm_lufs"]["K-weighting"], None, 0.05),
        ("DeMan", lambda r: r["pyloudnorm_lufs"]["DeMan"], None, 0.05),
        ("loudnorm", lambda r: r["loudnorm_input_lufs"], None, 0.05),
        ("ebur128", lambda r: r["ebur128_summary_lufs"], -70, 0.11),
    ):
        reference = read(checks["mono_1khz"])
        if (read(checks["silence"]) != silence
                or abs(read(checks["mono_half_amplitude"]) - reference + 6.0206) > tolerance
                or abs(read(checks["stereo_dual_mono"]) - reference - 3.0103) > tolerance
                or abs(read(checks["gated_quiet_then_tone"]) - reference) > 0.3):
            raise ValueError(f"Analytic amplitude, channel, gating or silence control failed for {meter}")


def run(ffmpeg, ffprobe, files):
    time = np.arange(4 * RATE) / RATE
    tone = (0.1 * np.sin(2 * np.pi * 1000 * time)).reshape(-1, 1)
    controls = {
        "mono_1khz": tone, "mono_half_amplitude": tone / 2,
        "stereo_dual_mono": np.tile(tone, (1, 2)),
        "gated_quiet_then_tone": np.concatenate((tone / 100, tone)),
        "silence": np.zeros_like(tone),
    }
    checks = {name: measure(ffmpeg, signal) for name, signal in controls.items()}
    verify_controls(checks)
    media = []
    for path in files:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        metrics = measure(ffmpeg, decode(ffmpeg, ffprobe, path))
        media.append({"file": path.name, "file_sha256": digest, **metrics})
    ffmpeg_build = subprocess.check_output([ffmpeg, "-version"], text=True).splitlines()[0]
    return {"pyloudnorm_version": version("pyloudnorm"), "ffmpeg": ffmpeg_build,
            "analysis_rate": RATE, "controls": checks, "media": media}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--ffprobe", required=True, type=Path)
    parser.add_argument("media", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.ffmpeg, args.ffprobe, args.media), indent=2, allow_nan=False))
