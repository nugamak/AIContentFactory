"""Prepare reproducible overlap controls from verified solo passages of the same panel."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np


FPS = 25
SAMPLE_RATE = 16_000
WIDTH, HEIGHT = 426, 240
SPLIT_X = 182
LEFT_START = "25.6"
RIGHT_START = "2.4"
FRAMES = 160
SAMPLES = FRAMES * SAMPLE_RATE // FPS
PULSE_START, PULSE_END = 30, 130
PANEL_SHA = "f4da1d84fc8024293c88eab5b473660feb8794fd62ac60e7c411f7c7369e7bb1"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def decode(ffmpeg, asset, start, *options):
    return subprocess.check_output(
        [ffmpeg, "-nostdin", "-v", "error", "-ss", start, "-i", asset, *options, "pipe:1"],
        timeout=40,
    )


def video(ffmpeg, asset, start):
    raw = decode(ffmpeg, asset, start, "-t", "6.4", "-map", "0:v:0", "-an",
                 "-vf", "fps=25", "-pix_fmt", "yuv420p", "-f", "rawvideo")
    return np.frombuffer(raw, dtype=np.uint8).reshape(FRAMES, HEIGHT * WIDTH * 3 // 2).copy()


def splice_right(left, right):
    output = left.copy()
    offset = 0
    for w, h in ((WIDTH, HEIGHT), (WIDTH // 2, HEIGHT // 2), (WIDTH // 2, HEIGHT // 2)):
        limit = offset + w * h
        out_plane = output[:, offset:limit].reshape(FRAMES, h, w)
        right_plane = right[:, offset:limit].reshape(FRAMES, h, w)
        split = SPLIT_X * w // WIDTH
        out_plane[PULSE_START:PULSE_END, :, split:] = right_plane[:PULSE_END - PULSE_START, :, split:]
        offset = limit
    return output


def audio(ffmpeg, asset, start):
    raw = decode(ffmpeg, asset, start, "-t", "6.4", "-map", "0:a:0", "-vn",
                 "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le")
    signal = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768
    if len(signal) != SAMPLES:
        raise ValueError(f"Expected {SAMPLES} samples, got {len(signal)}")
    return signal


def pcm(path, signal):
    if np.max(np.abs(signal)) >= 1:
        raise ValueError("An overlap fixture would clip")
    path.write_bytes(np.rint(signal * 32767).astype("<i2").tobytes())


def encode(ffmpeg, picture, audio_path, path):
    subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-n", "-f", "rawvideo", "-pixel_format", "yuv420p",
         "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS), "-i", "pipe:0",
         "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", audio_path,
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "fast",
         "-crf", "17", "-threads", "2", "-c:a", "pcm_s16le", "-fflags", "+bitexact", path],
        input=picture.tobytes(), check=True, timeout=60,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "ffmpeg", "output-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    if digest(args.panel) != PANEL_SHA:
        raise ValueError("Use the earlier matched Wikimania panel bytes")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    left = video(args.ffmpeg, args.panel, LEFT_START)
    right = video(args.ffmpeg, args.panel, RIGHT_START)
    overlap = splice_right(left, right)

    left_audio = audio(args.ffmpeg, args.panel, LEFT_START)
    right_audio = audio(args.ffmpeg, args.panel, RIGHT_START)
    sample_start = PULSE_START * SAMPLE_RATE // FPS
    sample_end = PULSE_END * SAMPLE_RATE // FPS
    pulse_length = sample_end - sample_start
    right_pulse = right_audio[:pulse_length]
    rms_left = np.sqrt(np.mean(left_audio[sample_start:sample_end] ** 2))
    rms_right = np.sqrt(np.mean(right_pulse ** 2))
    if min(rms_left, rms_right) <= .001:
        raise ValueError("Expected speech in both source tracks")
    gain_left = .05 / rms_left
    gain_right = .05 / rms_right
    left_audio *= gain_left
    right_audio *= gain_right
    extra = np.zeros_like(left_audio)
    extra[sample_start:sample_end] = right_audio[:pulse_length]
    fixtures = {
        "left": ("left", left, left_audio, [[0, 160, [0]]]),
        "right": ("right", right, right_audio, [[0, 160, [1]]]),
        "overlap_equal": ("overlap", overlap, left_audio + extra, [[0, 30, [0]], [30, 130, [0, 1]], [130, 160, [0]]]),
        "overlap_quiet_right": ("overlap", overlap, left_audio + .2511886432 * extra,
                                [[0, 30, [0]], [30, 130, [0, 1]], [130, 160, [0]]]),
        "muted_overlap_picture": ("overlap", overlap, np.zeros_like(left_audio), [[0, 160, []]]),
    }
    receipt = {
        "source_sha256": PANEL_SHA, "fps": FPS, "audio_rate": SAMPLE_RATE, "split_x": SPLIT_X,
        "frames": FRAMES, "audio_samples_per_clip": SAMPLES,
        "source_solo_start_s": [float(LEFT_START), float(RIGHT_START)],
        "added_right_pulse_frames": [PULSE_START, PULSE_END],
        "gains": {"left": float(gain_left), "right": float(gain_right), "quiet_relative_db": -12},
        "clips": {},
    }
    for name, (picture_key, picture, signal, labels) in fixtures.items():
        wave_bytes = args.output_dir / f"{name}.pcm"
        master = args.output_dir / f"{name}.mkv"
        pcm(wave_bytes, signal)
        encode(args.ffmpeg, picture, wave_bytes, master)
        receipt["clips"][name] = {
            "file": master.name, "sha256": digest(master), "pcm_sha256": digest(wave_bytes),
            "picture_key": picture_key, "labels": labels,
        }
    (args.output_dir / "fixtures.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
