"""Compare the separately installed MoviePy 1.0.3 resize/compositor with the FFmpeg Beacon control."""
import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portrait", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Choose a new directory in an existing parent")
    digest = hashlib.sha256(args.portrait.read_bytes()).hexdigest()
    if digest != "fab11e55eeb3619ed75ae8ecc221a507c77a3377f858e1aa10cf3bcd7d7d5ba9" or version("moviepy") != "1.0.3":
        parser.error("Provide the approved Beacon portrait and the qualified MoviePy 1.0.3 runtime")
    os.environ["FFMPEG_BINARY"] = str(args.ffmpeg.resolve(strict=True))
    started = time.perf_counter()
    import numpy as np
    import psutil
    from PIL import Image
    from moviepy.video.VideoClip import ImageClip
    from moviepy.video.compositing.CompositeVideoClip import CompositeVideoClip
    from moviepy.video.fx.resize import resize

    def zoom(t):
        position = min(1.0, t / 2)
        return 1 / (1 - 0.2 * position ** 2 * (3 - 2 * position))

    with Image.open(args.portrait) as original:
        pixels = np.array(original.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS))
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        stage = Path(temp) / "control"
        stage.mkdir()
        movie = stage / "scene.mp4"
        before_render = time.perf_counter()
        with ImageClip(pixels, duration=17 / 8) as still:
            moving = resize(still, zoom).set_position("center")
            with CompositeVideoClip([moving], size=(256, 256), bg_color=(0, 0, 0)) as result:
                result.write_videofile(str(movie), fps=8, codec="libx264", audio=False, threads=2,
                                       ffmpeg_params=["-movflags", "+faststart"], logger=None)
        finished = time.perf_counter()
        info = {
            "method": "MoviePy 1.0.3 resize and CompositeVideoClip",
            "reference_sha256": digest,
            "mp4_sha256": hashlib.sha256(movie.read_bytes()).hexdigest(),
            "fps": 8,
            "frames": 17,
            "render_s": round(finished - before_render, 4),
            "import_through_encode_s": round(finished - started, 4),
            "python_peak_working_set_bytes": getattr(psutil.Process().memory_info(), "peak_wset", None),
        }
        (stage / "receipt.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        stage.rename(args.output)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
