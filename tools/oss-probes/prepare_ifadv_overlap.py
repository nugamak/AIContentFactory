"""Prepare a natural two-camera IFADV excerpt using its published word alignment."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess


ALIGNMENT_SHA256 = "27526eb43bc114f8dbd0154141ba684d607d9674346d7758092067d2b719e85a"
FPS = 25
RATE = 16_000
WINDOW = 10
CLIP_WINDOWS = 32


def words(path):
    rows = path.read_bytes().decode("latin-1").splitlines()
    tiers = {}
    for index, row in enumerate(rows):
        if row != '"IntervalTier"':
            continue
        name = rows[index + 1].strip('"')
        # The short TextGrid repeats the names on later phoneme tiers.
        if name not in ("spreker1", "spreker2") or name in tiers:
            continue
        n = int(rows[index + 4])
        first = index + 5
        spans = []
        for start, end, token in zip(rows[first:first + n * 3:3], rows[first + 1:first + n * 3:3],
                                     rows[first + 2:first + n * 3:3], strict=True):
            token = token.strip('"')
            if token not in {"sil", "sp", "pau", "ggg", "xxx"} and any(char.isalpha() for char in token):
                spans.append((float(start), float(end)))
        tiers[name] = spans
    return tiers["spreker1"], tiers["spreker2"]


def window_label(tiers, index):
    start = index * WINDOW / FPS
    end = (index + 1) * WINDOW / FPS
    left, right = [
        [(max(x, start), min(y, end)) for x, y in side if x < end and start < y]
        for side in tiers
    ]
    simultaneous = sum(max(0, min(b, d) - max(a, c)) for a, b in left for c, d in right)
    totals = [sum(b - a for a, b in side) for side in (left, right)]
    if simultaneous >= .10:
        return (0, 1)
    if totals[0] >= .20 and totals[1] <= .05:
        return (0,)
    if totals[1] >= .20 and totals[0] <= .05:
        return (1,)
    if max(totals) <= .025:
        return ()
    return None


def select(tiers):
    labels = [window_label(tiers, index) for index in range(750 + CLIP_WINDOWS)]
    for start in range(225, 750):
        window = labels[start:start + CLIP_WINDOWS]
        counts = Counter(window)
        if min(counts[(0, 1)], counts[(0,)], counts[(1,)]) >= 4:
            return start * WINDOW / FPS, window
    raise ValueError("No balanced IFADV excerpt in the declared search range")


def download_window(args, start, output):
    def pane(index, width, tag):
        return (f"[{index}:v]fps={FPS},scale={width}:240:force_original_aspect_ratio=decrease:"
                f"force_divisible_by=2,pad={width}:240:(ow-iw)/2:(oh-ih)/2,setsar=1[{tag}]")

    graph = ";".join((pane(0, 212, "l"), pane(1, 214, "r"), "[l][r]hstack=inputs=2[v]"))
    command = [args.ffmpeg, "-nostdin", "-v", "error", "-n"]
    for stream in (args.camera_a, args.camera_b, args.audio):
        command.extend(("-rw_timeout", "12000000", "-ss", f"{start:.3f}", "-i", stream))
    command.extend(("-t", "12.8", "-filter_complex", graph, "-map", "[v]", "-map", "2:a:0",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "17",
                    "-threads", "2", "-ar", str(RATE), "-c:a", "pcm_s16le", "-fflags", "+bitexact", output))
    subprocess.run(command, timeout=100, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("alignment", "ffmpeg", "output-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("camera-a", "camera-b", "audio"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    if hashlib.sha256(args.alignment.read_bytes()).hexdigest() != ALIGNMENT_SHA256:
        raise ValueError("Expected the pinned DVA1A TextGrid")
    start, labels = select(words(args.alignment))
    print("Selected", start, "seconds with label counts", dict(Counter(labels)), flush=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / "ifadv.mkv"
    download_window(args, start, output)
    mono = subprocess.check_output(
        [args.ffmpeg, "-nostdin", "-v", "error", "-i", output, "-map", "0:a:0", "-vn",
         "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"],
        timeout=30,
    )
    expected_samples = CLIP_WINDOWS * WINDOW * RATE // FPS
    if len(mono) != 2 * expected_samples:
        raise ValueError(f"Expected {expected_samples} audio samples, got {len(mono) // 2}")
    receipt = {
        "fps": FPS, "frames": CLIP_WINDOWS * WINDOW, "audio_rate": RATE, "split_x": 212,
        "alignment_sha256": ALIGNMENT_SHA256, "source_start_s": start,
        "source_duration_s": CLIP_WINDOWS * WINDOW / FPS,
        "sources": {"camera_a": args.camera_a, "camera_b": args.camera_b, "stereo_audio": args.audio},
        "selection": "first 32-window excerpt after 90 s with 4 or more cases of both and each solo",
        "clips": {
            "ifadv": {
                "file": output.name, "picture_key": "ifadv", "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "pcm_sha256": hashlib.sha256(mono).hexdigest(),
                "labels": [[i * WINDOW, (i + 1) * WINDOW, speakers] for i, speakers in enumerate(labels)
                           if speakers is not None],
            },
        },
    }
    (args.output_dir / "fixtures.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
