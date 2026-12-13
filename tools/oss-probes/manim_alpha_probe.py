"""Render a synthetic area graphic and check its alpha through an FFmpeg composite."""
import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from manim import BLUE, GREEN, LEFT, RIGHT, WHITE, YELLOW, FadeIn, FadeOut, Rectangle, Scene, VGroup, linear
import numpy as np


class AreaIdentity(Scene):
    def construct(self):
        # An original geometric sketch of (a+b)^2 as four rectangles. No fonts or external artwork.
        tiles = VGroup(*(Rectangle(width=w, height=h, color=WHITE, stroke_width=2,
                                   fill_color=color, fill_opacity=0.8).move_to([x, y, 0])
                         for w, h, x, y, color in [(2, 2, -0.5, 0.5, BLUE), (1, 2, 1, 0.5, GREEN),
                                                   (2, 1, -0.5, -1, GREEN), (1, 1, 1, -1, YELLOW)]))
        tiles.shift(LEFT * 2)
        self.wait(0.25)
        self.play(FadeIn(tiles), run_time=0.5)
        self.play(tiles.animate.shift(RIGHT * 3), run_time=0.5, rate_func=linear)
        self.play(FadeOut(tiles), run_time=0.5)
        self.wait(0.25)


def quiet(ffmpeg, *args):
    return subprocess.run([str(ffmpeg), "-v", "error", *args], check=True, capture_output=True, timeout=30).stdout


def measure(ffmpeg, ffprobe, output):
    output.mkdir(parents=True, exist_ok=True)
    started = perf_counter()
    subprocess.run([sys.executable, "-m", "manim", "--renderer", "cairo", "--format", "mov", "--transparent",
                    "--disable_caching", "--resolution", "320,180", "--fps", "24", "--media_dir", str(output),
                    "-o", "manim-probe-overlay", __file__, "AreaIdentity"], check=True, timeout=90)
    render_seconds = perf_counter() - started
    overlay, = (item for item in output.rglob("manim-probe-overlay.mov") if "partial_movie_files" not in item.parts)
    metadata = json.loads(quiet(ffprobe, "-show_entries", "stream=codec_name,pix_fmt,nb_frames,duration", "-of", "json", str(overlay)))
    raw_flags = ["-an", "-threads", "1", "-c:v", "rawvideo", "-pix_fmt", "rgba", "-f", "rawvideo", "-"]

    def frames(data):
        return np.frombuffer(data, dtype=np.uint8).reshape((-1, 180, 320, 4))

    rgba = frames(quiet(ffmpeg, "-i", str(overlay), *raw_flags))
    alpha = rgba[..., 3]
    assert len(alpha) == 48 and not np.any(alpha[:6]) and not np.any(alpha[-6:])
    assert np.any((alpha[14] > 0) & (alpha[14] < 255))
    left = float(np.where(alpha[17] > 128)[1].mean())
    right = float(np.where(alpha[29] > 128)[1].mean())
    assert right - left > 40, (left, right)

    background = ["-f", "lavfi", "-i", "color=c=0x284465:s=320x180:r=24:d=2,format=rgba"]
    plate = frames(quiet(ffmpeg, *background, *raw_flags))
    overlay_map = ["-filter_complex_threads", "1", *background, "-i", str(overlay), "-filter_complex",
                   "[0:v][1:v]overlay=format=rgb,format=rgba[out]", "-map", "[out]"]
    composite = frames(quiet(ffmpeg, *overlay_map, *raw_flags))
    assert composite.shape == plate.shape == rgba.shape
    changed = np.any(composite[..., :3] != plate[..., :3], axis=-1)
    assert not np.any(changed & (alpha == 0))
    assert np.any(changed[17]) and np.any(changed[29])
    preview = output / "composited.mp4"
    quiet(ffmpeg, "-y", *overlay_map, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(preview))
    evidence = {"python": sys.version.split()[0], "manim": version("manim"), "av": version("av"),
                "render_seconds": round(render_seconds, 3), "codec": metadata["streams"][0],
                "frames": len(alpha), "fully_transparent_frames": [i for i, mask in enumerate(alpha) if not np.any(mask)],
                "alpha_centroid_x_px": {"frame17": left, "frame29": right},
                "different_pixels_outside_alpha": int((changed & (alpha == 0)).sum()),
                "overlay_sha256": sha256(overlay.read_bytes()).hexdigest()}
    (output / "manim-alpha-results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffmpeg", type=Path)
    parser.add_argument("ffprobe", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.ffmpeg.resolve(), args.ffprobe.resolve(), args.output.resolve())
