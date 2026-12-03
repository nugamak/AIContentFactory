"""Time a plain FFmpeg camera move on the square, owned Beacon portrait used in the VACE trial."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portrait", type=Path)
    parser.add_argument("output", type=Path, help="a new directory")
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--frames", type=int, choices=(17, 41), default=17)
    args = parser.parse_args()
    digest = hashlib.sha256(args.portrait.read_bytes()).hexdigest()
    if digest != "fab11e55eeb3619ed75ae8ecc221a507c77a3377f858e1aa10cf3bcd7d7d5ba9":
        parser.error("Provide the approved square Beacon front crop")
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Choose a new directory in an existing parent")
    end = args.frames - 1
    zoom = f"1/(1-0.2*pow(on/{end},2)*(3-2*on/{end}))"
    filters = (f"scale=1024:1024:flags=lanczos,zoompan=z='{zoom}':x='iw/2-iw/zoom/2':"
               f"y='ih/2-ih/zoom/2':d={args.frames}:s=256x256:fps=8")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        stage = Path(temp) / "control"
        stage.mkdir()
        video = stage / "scene.mp4"
        started = time.perf_counter()
        subprocess.run([args.ffmpeg, "-v", "error", "-nostdin", "-n", "-protocol_whitelist", "file",
                        "-f", "image2", "-pattern_type", "none", "-c:v", "png", "-i", args.portrait,
                        "-vf", filters, "-frames:v", str(args.frames), "-map_metadata", "-1", "-an",
                        "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-movflags", "+faststart", video],
                       check=True, timeout=60)
        elapsed = time.perf_counter() - started
        report = {"method": "FFmpeg zoompan camera control", "reference_sha256": digest, "frames": args.frames, "fps": 8,
                  "mp4_sha256": hashlib.sha256(video.read_bytes()).hexdigest(), "encode_wall_s": round(elapsed, 4),
                  "ffmpeg": subprocess.check_output([args.ffmpeg, "-version"], text=True).splitlines()[0]}
        (stage / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        stage.rename(args.output)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
