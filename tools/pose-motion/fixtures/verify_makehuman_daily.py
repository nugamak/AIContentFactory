"""Verify mouth poses and source audio after a 15-second portrait take passes through Daily."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

import numpy as np

from piper_cues import read_track
from verify_spoken_cut import utterance_scores


def verify(take, daily, narration, ffmpeg, ffprobe):
    source = take / "scene.mp4"
    movie = daily / "daily.mp4"
    render = json.loads((take / "receipt.json").read_bytes())
    receipt = json.loads((daily / "receipt.json").read_bytes())
    wav = narration / "narration.wav"
    timing = wav.with_suffix(".alignment.json")
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    shapes, alignment = read_track(timing, wav, digest, 360)
    if not (receipt["narration"]["sha256"] == digest == render["wav_sha256"]
            and receipt["frames"][0]["sha256"] == render["mp4_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
            and receipt["sha256"] == hashlib.sha256(movie.read_bytes()).hexdigest()
            and "".join(shapes) == render["shapes"]):
        raise ValueError("Source narration, animation or Daily cut differs from the original receipt")
    streams = json.loads(subprocess.check_output([ffprobe, "-v", "error", "-show_streams", "-of", "json", movie],
                                                 timeout=30))["streams"]
    if len(streams) != 2 or {s["codec_name"] for s in streams} != {"h264", "aac"}:
        raise ValueError("Expected H.264 and AAC streams")
    video = next(s for s in streams if s["codec_type"] == "video")
    if ((video["width"], video["height"], video["nb_frames"], video["r_frame_rate"]) != (480, 854, "360", "24/1")
            or any(float(s["duration"]) != 15 or float(s["start_time"]) != 0 for s in streams)):
        raise ValueError("Daily must deliver both full fifteen-second timelines")

    def mouth_frames(path, y):
        raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", path, "-an", "-vf", f"crop=112:64:176:{y}",
                                      "-f", "rawvideo", "-pix_fmt", "gray", "-"], timeout=45)
        return np.frombuffer(raw, np.uint8).reshape(360, 64*112)

    # Daily centers the 480x600 portrait inside its 480x854 yuv420p canvas.
    original = mouth_frames(source, 300)
    edited = mouth_frames(movie, 426)
    labels = sorted(set(shapes))
    templates = np.stack([np.median(original[np.array(shapes) == s], axis=0) for s in labels])
    closest = [labels[np.abs(templates-frame).mean(axis=1).argmin()] for frame in edited]
    matches = sum(a == b for a, b in zip(shapes, closest, strict=True))
    if matches != len(shapes):
        raise ValueError(f"{len(shapes)-matches} encoded mouth poses differ from the Piper clock")
    rate = alignment["sample_rate"]
    with wave.open(str(wav), "rb") as track:
        pcm = np.frombuffer(track.readframes(track.getnframes()), "<i2").astype(np.float64)
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-vn", "-ac", "1", "-ar", str(rate),
                                   "-f", "s16le", "-"], timeout=45)
    decoded = np.frombuffer(raw, "<i2").astype(np.float64)
    utterances = utterance_scores(decoded, pcm, json.loads(timing.read_bytes())["phonemes"], rate)
    return {"master_sha256": receipt["sha256"], "decoded_pose_matches": matches, "poses": labels,
            "utterances": utterances, "sample_rate": rate}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("take", "daily", "narration", "ffmpeg", "ffprobe"):
        parser.add_argument(name, type=Path)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
