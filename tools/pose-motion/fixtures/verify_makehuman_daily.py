"""Verify mouth poses and source audio after a 15-second portrait take passes through Daily."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

import numpy as np

from piper_cues import read_track
from makehuman_speech import PHONE_SHAPES
from verify_spoken_cut import utterance_scores


def verify(take, daily, narration, ffmpeg, ffprobe, step_take=None):
    source = take / "scene.mp4"
    movie = daily / "daily.mp4"
    render = json.loads((take / "receipt.json").read_bytes())
    receipt = json.loads((daily / "receipt.json").read_bytes())
    wav = narration / "narration.wav"
    timing = wav.with_suffix(".alignment.json")
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    shapes, alignment = read_track(timing, wav, digest, 360, phone_shapes=PHONE_SHAPES[render.get("consonants", "legacy")])
    if not (receipt["narration"]["sha256"] == digest == render["wav_sha256"]
            and render["alignment_sha256"] == alignment["alignment_sha256"]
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
    comparison = {}
    if step_take is not None:
        step = json.loads((step_take / "receipt.json").read_bytes())
        step_video = step_take / "scene.mp4"
        if (render.get("articulation") != "blend" or step.get("articulation") or
                any(step.get(k) != render.get(k) for k in ("mouth_assets", "consonants", "th_tongue_tip")) or
                any(step[k] != render[k] for k in ("shapes", "alignment_sha256", "wav_sha256", "frames", "fps"))
                or hashlib.sha256(step_video.read_bytes()).hexdigest() != step["mp4_sha256"]):
            raise ValueError("Compare the verified held and blended versions of the same take")
        for mode, pixels in (("step", mouth_frames(step_video, 300)), ("blend", original)):
            motion = np.abs(np.diff(pixels.astype(np.int16), axis=0)).mean(axis=1)
            comparison[mode] = {"p95_mouth_change": round(float(np.percentile(motion, 95)), 4),
                                "max_mouth_change": round(float(np.max(motion)), 4)}
    keys = render.get("frame_pose_keys", shapes)
    if len(keys) != len(shapes) or sorted(set(keys)) != render["rendered_poses"]:
        raise ValueError("Rendered frame sequence disagrees with the verified pose set")
    labels = sorted(set(keys))
    templates = np.stack([np.median(original[np.array(keys) == s], axis=0) for s in labels])
    closest = [labels[np.abs(templates-frame).mean(axis=1).argmin()] for frame in edited]
    matches = sum(a == b for a, b in zip(keys, closest, strict=True))
    if matches != len(shapes):
        differences = [(i, expected, actual) for i, (expected, actual) in enumerate(zip(keys, closest, strict=True))
                       if expected != actual]
        raise ValueError(f"{len(differences)} encoded mouth poses differ (frame, expected, nearest): {differences[:6]}")
    rate = alignment["sample_rate"]
    with wave.open(str(wav), "rb") as track:
        pcm = np.frombuffer(track.readframes(track.getnframes()), "<i2").astype(np.float64)
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-vn", "-ac", "1", "-ar", str(rate),
                                   "-f", "s16le", "-"], timeout=45)
    decoded = np.frombuffer(raw, "<i2").astype(np.float64)
    utterances = utterance_scores(decoded, pcm, json.loads(timing.read_bytes())["phonemes"], rate)
    result = {"master_sha256": receipt["sha256"], "decoded_pose_matches": matches, "poses": labels,
              "utterances": utterances, "sample_rate": rate}
    if comparison:
        result["mouth_motion"] = comparison
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("take", "daily", "narration", "ffmpeg", "ffprobe"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--step-take", type=Path, help="Compare adjacent-frame mouth changes on the same recorded speech")
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
