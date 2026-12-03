"""Prepare a neutral original Tavi portrait or compare a five-second Wan wink against the rig."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "factory/backend/avatar"))
from execute_tavi import Scene, draw_face, tavi_assets


def portrait(right_blink):
    geometry, mapping = tavi_assets()
    scene = Scene(256, 440)
    for _, center, radii, material, tilt in geometry["parts"]:
        scene.ellipsoid(center, radii, material, tilt)
    expression = dict.fromkeys(mapping["channels"], 0.0)
    expression["eyeBlinkRight"] = right_blink
    draw_face(scene, expression)
    return scene.rgb[92:348]


def eye_areas(image):
    red, green, blue = image.astype("int16").transpose(2, 0, 1)
    amber = (red > 90) & (red > green + 18) & (green > blue + 28)
    return [int(amber[93:120, x1:x2].sum()) for x1, x2 in ((84, 122), (133, 169))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("reference", help="export the verified rig in its rest pose")
    prepare.add_argument("png", type=Path)
    inspect = commands.add_parser("inspect", help="measure eye area in the 41-frame first-frame probe")
    inspect.add_argument("take", type=Path, help="directory with scene.mp4 and receipt.json")
    inspect.add_argument("--ffmpeg", required=True, type=Path)
    args = parser.parse_args()
    neutral = portrait(0.0)
    if args.command == "reference":
        with args.png.open("xb") as file:
            Image.fromarray(neutral).save(file, format="PNG")
        print(hashlib.sha256(args.png.read_bytes()).hexdigest())
        return
    receipt = json.loads((args.take / "receipt.json").read_bytes())
    movie = args.take / "scene.mp4"
    if (receipt["frames"] != 41 or receipt["fps"] != 8 or receipt["dimensions"] != [256, 256]
            or receipt["reference_sha256"] != "7777b74b241c9e5ac7f3b463af689a5767f5442ffb2c69e58e494878af010cd6"
            or receipt["mp4_sha256"] != hashlib.sha256(movie.read_bytes()).hexdigest()):
        raise ValueError("Expected the matched Tavi reference and five-second probe")
    raw = subprocess.check_output([args.ffmpeg, "-v", "error", "-i", movie, "-an", "-frames:v", "42",
                                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    frames = np.frombuffer(raw, np.uint8).reshape(41, 256, 256, 3)
    areas = np.array([eye_areas(frame) for frame in frames])
    print(json.dumps({
        "neutral_left_right_px": eye_areas(neutral),
        "authored_wink_left_right_px": eye_areas(portrait(0.99)),
        "decoded_left_right_min_px": areas.min(axis=0).tolist(),
        "decoded_left_right_max_px": areas.max(axis=0).tolist(),
        "decoded_rgb_sha256": hashlib.sha256(raw).hexdigest(),
    }, indent=2))


if __name__ == "__main__":
    main()
