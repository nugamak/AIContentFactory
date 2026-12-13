import argparse
import array
import hashlib
import json
import math
import subprocess
from pathlib import Path


FRAMES = (12, 118, 120, 239, 240, 359)
RATE = 48000


def run(program, *args):
    return subprocess.check_output([program, "-v", "error", *map(str, args)], timeout=45)


def picture(ffmpeg, path):
    selector = "+".join(f"eq(n,{n})" for n in FRAMES)
    data = run(ffmpeg, "-i", path, "-an", "-vf", f"select='{selector}',format=rgb24,crop=1:1:iw/2:ih/2",
               "-fps_mode", "passthrough", "-threads:v", 1, "-f", "rawvideo", "-")
    if len(data) != 3 * len(FRAMES):
        raise ValueError(f"{path}: only {len(data) // 3} samples decoded")
    return {frame: list(data[i:i+3]) for i, frame in zip(range(0, len(data), 3), FRAMES, strict=True)}


def audio(ffmpeg, path):
    data = run(ffmpeg, "-i", path, "-map", "0:a:0", "-ac", 2, "-ar", RATE, "-f", "f32le", "-")
    samples = array.array("f", data)
    block = RATE // 50 * 2
    ranges = []
    level = []
    for i in range(len(samples) // block):
        values = samples[i * block:(i + 1) * block]
        rms = math.sqrt(sum(x * x for x in values) / len(values))
        if rms >= 0.02:
            if not ranges or ranges[-1][1] != i:
                ranges.append([i, i + 1])
                level.append([])
            else:
                ranges[-1][1] += 1
            level[-1].append(rms)
    return {
        "rate": RATE, "channels": 2, "decoded_samples": len(samples) // 2,
        "decoded_pcm_sha256": hashlib.sha256(data).hexdigest(),
        "active_20ms_windows": [[a / 50, b / 50] for a, b in ranges],
        "mean_active_rms": [sum(values) / len(values) for values in level],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ffmpeg", type=Path)
    parser.add_argument("ffprobe", type=Path)
    parser.add_argument("picture", type=Path)
    parser.add_argument("exports", type=Path, nargs="+")
    args = parser.parse_args()
    control = {}
    for path in [args.picture, *args.exports]:
        streams = json.loads(run(args.ffprobe, "-show_entries",
                                 "stream=codec_type,width,height,r_frame_rate,start_time,duration,sample_rate,channels",
                                 "-of", "json", path))["streams"]
        control[path.name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "streams": streams, "frame_rgb": picture(args.ffmpeg, path),
            "audio": audio(args.ffmpeg, path) if any(s["codec_type"] == "audio" for s in streams) else None,
        }
    print(json.dumps(control, indent=2))


if __name__ == "__main__":
    main()
