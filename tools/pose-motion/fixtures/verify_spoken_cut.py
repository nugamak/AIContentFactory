"""Verify an exported 15-second Beacon Daily cut against its approved speech take."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

import numpy as np
from scipy.signal import correlate

from piper_cues import read_track
from render_beacon_tilt import measure_mouths


def utterance_scores(decoded, original, phones, rate):
    """Measure each spoken region between authored pauses on its original sample clock."""
    cursor = start = 0
    regions = []
    for phone, length in phones:
        if phone == "sil":
            if cursor > start:
                regions.append((start, cursor))
            start = cursor + length
        cursor += length
    if start < cursor:
        regions.append((start, cursor))
    if not regions:
        raise ValueError("No utterances in timing packet")
    scores = []
    for start, end in regions:
        source = original[start:end]
        # Allow either sign of displacement, including at the first audio sample.
        margin = rate // 4
        segment = np.pad(decoded[max(0, start-margin):end+margin],
                         (max(0, margin-start), max(0, end+margin-len(decoded))))
        lag = int(np.argmax(correlate(segment, source, mode="valid", method="fft"))) - margin
        coefficient = np.corrcoef(decoded[start:end], source)[0, 1]
        if abs(lag) * 24 >= rate or not coefficient > .95:
            raise ValueError(f"Speech differs at sample {start}: lag={lag}, correlation={coefficient}")
        scores.append({"start_sample": start, "end_sample": end, "lag_samples": lag,
                       "zero_lag_correlation": round(float(coefficient), 6)})
    return scores


def verify(movie, voice, take, portrait, ffmpeg, ffprobe):
    streams = json.loads(subprocess.check_output([ffprobe, "-v", "error", "-show_streams", "-of", "json", movie],
                                                  timeout=30))["streams"]
    if len(streams) != 2 or {s["codec_type"] for s in streams} != {"video", "audio"}:
        raise ValueError("Expected one video stream and one audio stream")
    video = next(s for s in streams if s["codec_type"] == "video")
    audio = next(s for s in streams if s["codec_type"] == "audio")
    if (video["codec_name"], video["width"], video["height"], video["r_frame_rate"], video["nb_frames"],
            audio["codec_name"]) != ("h264", 480, 480, "24/1", "360", "aac"):
        raise ValueError("Expected the 480-square, 24 fps Daily export with one AAC track")
    if any(float(s["start_time"]) != 0 or float(s["duration"]) != 15 for s in streams):
        raise ValueError("Both presentation timelines must span the full 15 seconds from zero")
    wav = voice / "narration.wav"
    timing = wav.with_suffix(".alignment.json")
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    shapes, alignment = read_track(timing, wav, digest, 360)
    if take["speech"]["wav_sha256"] != digest or take["speech"]["alignment"] != alignment:
        raise ValueError("Narration differs from the original speaking take")
    matrix = np.asarray(portrait["source_to_crop"], dtype=np.float32)[:2]
    mouths = measure_mouths(movie, ffmpeg, shapes, matrix, take["head_rotation_degrees"])
    rate = alignment["sample_rate"]
    with wave.open(str(wav), "rb") as track:
        original = np.frombuffer(track.readframes(track.getnframes()), "<i2").astype(np.float64)
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-vn", "-ac", "1",
                                   "-ar", str(rate), "-f", "s16le", "-"], timeout=45)
    decoded = np.frombuffer(raw, "<i2").astype(np.float64)
    if len(decoded) < len(original):
        raise ValueError("Decoded audio ends before narration")
    scores = utterance_scores(decoded, original, json.loads(timing.read_bytes())["phonemes"], rate)
    return {"master_sha256": hashlib.sha256(movie.read_bytes()).hexdigest(), "wav_sha256": digest,
            "frames_checked": mouths["frames_checked"], "mouth_shape_counts": mouths["counts"],
            "sample_rate": rate, "utterances": scores}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("movie", "voice_directory", "take_receipt", "portrait_receipt"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--ffprobe", required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.movie, args.voice_directory, json.loads(args.take_receipt.read_bytes()),
                    json.loads(args.portrait_receipt.read_bytes()), args.ffmpeg, args.ffprobe)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
