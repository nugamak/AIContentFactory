"""Render an authored head tilt using the same original Beacon portrait framing as the Wan trial."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw

from render_beacon import CREAM, FIXED_ORDER, INK, body_layers, compose
from piper_cues import read_track
from rhubarb_cues import MOUTHS, draw_mouth


PORTRAIT_SHA256 = "fab11e55eeb3619ed75ae8ecc221a507c77a3377f858e1aa10cf3bcd7d7d5ba9"


def tilt_at(position, peak):
    # Ease to the target, hold from 40% to 60%, and return to the exact starting pose.
    fraction = min(position, 1 - position, 0.4) / 0.4
    return peak * fraction ** 2 * (3 - 2 * fraction)


def measure_mouths(movie, ffmpeg, shapes, crop, degrees):
    # Undo the known camera and head transforms. Classify each decoded mouth against all seven drawings.
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-an", "-vf", "scale=256:256", "-f", "rawvideo",
                                   "-pix_fmt", "rgb24", "-"], timeout=45)
    frames = np.frombuffer(raw, np.uint8).reshape(len(shapes), 256, 256, 3)
    templates = {}
    for label in MOUTHS:
        image = Image.new("RGB", (320, 320), CREAM)
        draw_mouth(ImageDraw.Draw(image), label, INK, CREAM)
        templates[label] = np.asarray(image)[128:138, 140:172].astype(np.int16)
    for i, (frame, expected) in enumerate(zip(frames, shapes)):
        angle = tilt_at(i / (len(shapes) - 1), degrees)
        rotation = cv2.getRotationMatrix2D((156, 142), angle, 1)
        forward = crop @ np.vstack((rotation, [0, 0, 1]))
        view = cv2.warpAffine(frame, forward, (320, 320), flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR)
        region = view[128:138, 140:172].astype(np.int16)
        closest = min(templates, key=lambda label: np.abs(region - templates[label]).mean())
        if closest != expected:
            raise ValueError(f"Decoded frame {i}: expected mouth {expected}, observed {closest}")
    return {"frames_checked": len(shapes), "counts": {label: shapes.count(label) for label in MOUTHS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portrait", type=Path, help="directory with the original portrait.png and its crop receipt")
    parser.add_argument("output", type=Path, help="new directory for the silent shot and its receipt")
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--frames", type=int, choices=(41, 120, 121, 360),
                        help="41 or 121 frames at 8 fps for comparison, 120 or 360 at 24 fps for speech")
    parser.add_argument("--audio", type=Path, help="original mono Piper WAV identifying the mouth timing")
    parser.add_argument("--piper-alignment", type=Path, help="native timing packet for that WAV")
    parser.add_argument("--degrees", type=int, choices=range(-20, 21), default=-18, metavar="[-20,20]")
    args = parser.parse_args()
    if bool(args.audio) != bool(args.piper_alignment):
        parser.error("Provide both --audio and --piper-alignment for a speaking gesture")
    if args.frames is None:
        args.frames = 360 if args.audio else 121
    if args.frames not in ((120, 360) if args.audio else (41, 121)):
        parser.error("Choose 120 or 360 frames with speech, or 41 or 121 without speech")
    fps = 24 if args.audio else 8
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Choose a new directory in an existing parent")
    source = args.portrait / "portrait.png"
    if hashlib.sha256(source.read_bytes()).hexdigest() != PORTRAIT_SHA256:
        parser.error("Expected the original Beacon crop")
    crop = json.loads((args.portrait / "receipt.json").read_bytes())
    matrix = np.asarray(crop["source_to_crop"], dtype=np.float32)[:2]
    with Image.open(source) as image:
        reference = np.array(image.convert("RGB"))
    poses = json.loads(Path(__file__).with_name("beacon-poses.json").read_bytes())
    rest = poses["authoring"]["shoulder_elbow_hand"]["rest"]
    torso, head = body_layers()
    base = compose(torso, rest, FIXED_ORDER)
    neutral = head.copy()
    ImageDraw.Draw(neutral).rounded_rectangle((145, 128, 167, 134), radius=3, fill=INK)
    upright = base.copy()
    upright.paste(neutral, mask=neutral.getchannel("A"))
    if not np.array_equal(cv2.warpAffine(np.asarray(upright), matrix, (256, 256)), reference):
        raise ValueError("The rest pose differs from the original portrait")
    timing = {}
    layers = {None: neutral}
    shapes = [None] * args.frames
    if args.audio:
        wav_sha = hashlib.sha256(args.audio.read_bytes()).hexdigest()
        shapes, alignment = read_track(args.piper_alignment, args.audio, wav_sha, args.frames)
        timing = {"wav_sha256": wav_sha, "alignment": alignment,
                  "shape_track_sha256": hashlib.sha256("".join(shapes).encode("ascii")).hexdigest()}
        for label in set(shapes):
            layers[label] = head.copy()
            draw_mouth(ImageDraw.Draw(layers[label]), label, INK, CREAM)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        stage = Path(temp) / "take"
        stage.mkdir()
        movie = stage / "scene.mp4"
        command = [args.ffmpeg, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "256x256",
                   "-r", str(fps), "-i", "pipe:0", "-an", "-c:v", "libx264", "-threads", "2",
                   "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            try:
                for index in range(args.frames):
                    angle = tilt_at(index / (args.frames - 1), args.degrees)
                    layer = layers[shapes[index]].rotate(angle, resample=Image.Resampling.BICUBIC, center=(156, 142))
                    frame = base.copy()
                    frame.paste(layer, mask=layer.getchannel("A"))
                    pixels = cv2.warpAffine(np.asarray(frame), matrix, (256, 256))
                    if not args.audio and index in (0, args.frames - 1) and not np.array_equal(pixels, reference):
                        raise ValueError("The rest pose differs from the original portrait")
                    encoder.stdin.write(pixels.tobytes())
                encoder.stdin.close()
                if encoder.wait(timeout=45):
                    raise RuntimeError("FFmpeg encoding failed")
            finally:
                if encoder.poll() is None:
                    encoder.kill()
        receipt = {
            "schema": "factory.beacon-authored-tilt.v1",
            "reference_sha256": PORTRAIT_SHA256,
            "frames": args.frames,
            "fps": fps,
            "head_rotation_degrees": args.degrees,
            "render_s": round(time.perf_counter() - started, 4),
            "mp4_sha256": hashlib.sha256(movie.read_bytes()).hexdigest(),
        }
        if args.audio:
            timing["decoded_mouths"] = measure_mouths(movie, args.ffmpeg, shapes, matrix, args.degrees)
            receipt["speech"] = timing
        (stage / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        stage.rename(args.output)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
