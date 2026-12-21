"""Generate controlled 9:16 shot layout inputs with FFmpeg. Use an owned vertical illustration."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess

# Each layout has a background and a list of (width, x, y) placements on a 576x1024 canvas.
LIGHT, INK, PAPER = "e9eef6", "172b42", "fffaf0"
BOARDS = {
    "demo": [(LIGHT, (520, 28, 36)), (INK, (1010, -422, -360)), (PAPER, (372, 102, 222))],
    "problem": [(INK, (674, 180, -122)), (INK, (468, 54, 60)), (INK, (406, 42, 105))],
    "comparison": [(LIGHT, (362, 30, 134)), (INK, (362, 30, 134)), (LIGHT, (244, 22, 234), (244, 310, 234))],
    "howto": [(PAPER, (194, 192, 504)), (PAPER, (194, 78, 504)), (PAPER, (194, 78, 504))],
    "objection": [(INK, (112, 232, 401)), (INK, (426, 75, 96)), (INK, (304, 136, 36), (112, 232, 610))],
    "sponsor": [(PAPER, (396, 90, 94)), (PAPER, (348, 114, 208)), (PAPER, (410, 83, 88))],
    "affiliate": [(LIGHT, (490, 43, 62)), (LIGHT, (920, -335, -281)), (LIGHT, (490, 43, 62))],
    "ugc": [(PAPER, (372, 102, 170)), (PAPER, (272, 245, 271)), (PAPER, (272, 245, 271))],
    "lesson": [(LIGHT, (318, 4, 201)), (LIGHT, (318, 4, 201)), (LIGHT, (318, 129, 201))],
    "story": [(INK, (369, 103, 180)), (INK, (232, 28, 284), (232, 316, 284)), (INK, (232, 28, 284), (232, 316, 284))],
    "creator": [(INK, (284, 146, 210)), (INK, (1152, -542, -440)), (INK, (392, 92, 83))],
}


def draw(ffmpeg, original, folder):
    folder.mkdir(exist_ok=False)
    for name, scenes in BOARDS.items():
        for i, (color, *tiles) in enumerate(scenes):
            graph = f"color=0x{color}:s=576x1024:d=1:r=1,format=rgb24"
            if name == "comparison" and i == 2:
                graph += f",drawbox=x=288:y=0:w=288:h=1024:c=0x{INK}:t=fill"
            if name == "howto" and i == 1:
                graph += ",drawbox=x=74:y=48:w=4:h=866:c=0x1675b2:t=fill"
            if name == "demo" and i == 2:
                graph += ",drawbox=x=42:y=44:w=492:h=926:c=0x295a86:t=4"
            graph += "[bg0];"
            if len(tiles) == 2:
                graph += "[0:v]split=2[a0][a1];"
            for j, (width, x, y) in enumerate(tiles):
                src = "0:v" if len(tiles) == 1 else f"a{j}"
                graph += (f"[{src}]scale={width}:-2:flags=lanczos[t{j}];"
                          f"[bg{j}][t{j}]overlay=x={x}:y={y}:format=rgb:shortest=1[bg{j+1}];")
            if name == "ugc" and i == 2:
                graph += "[bg1]drawbox=x=24:y=436:w=201:h=112:c=0x295a86:t=4[final];"
            if name == "lesson" and i in (1, 2):
                graph += ("[bg1]drawbox=x=88:y=68:w=5:h=824:c=0x126ca9:t=fill,"
                          "drawbox=x=483:y=68:w=5:h=824:c=0x126ca9:t=fill[final];")
            if name == "story" and i == 2:
                graph += "[bg2]drawbox=x=286:y=96:w=4:h=767:c=0x80e4ff:t=fill[final];"
            target = "[final]" if graph.endswith("[final];") else f"[bg{len(tiles)}]"
            subprocess.run([ffmpeg, "-v", "error", "-n", "-f", "image2", "-pattern_type", "none",
                            "-c:v", "png", "-i", original, "-filter_complex", graph.rstrip(";"),
                            "-map", target, "-frames:v", "1", "-update", "1",
                            folder / f"{name}-{i}.png"], check=True, timeout=30)
    (folder / "layouts.json").write_text(json.dumps({
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in [original, *sorted(folder.glob("*.png"))]
    }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    draw(args.ffmpeg, args.original, args.folder)
