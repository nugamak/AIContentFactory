"""Render and check the original Beacon layered fixture using Factory gesture landmarks."""
import argparse
import hashlib
import json
import math
import os
import subprocess
import tempfile
from contextlib import chdir
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat
import piper_cues
import rhubarb_cues

SIZE = (320, 320)
BG = (20, 38, 49)
INK = (24, 50, 59)
TEAL = (75, 156, 153)
CREAM = (246, 224, 172)
AMBER = (242, 157, 69)
BACK = (108, 157, 196)
SEQUENCE = ("rest", "back", "back", "both", "both", "front", "front", "rest")
FIXED_ORDER = ("left", "torso", "right")


def frame_orders(data, count):
    if "layer_order" not in data:
        return [FIXED_ORDER] * count
    changes = data["layer_order"]
    if not isinstance(changes, list) or not changes:
        raise ValueError("Expected layer changes starting at frame zero")
    orders = []
    for change in changes:
        frame, order = change["frame"], change["order"]
        if type(frame) is not int or frame < len(orders) or frame >= count or (not orders and frame != 0):
            raise ValueError("Layer frames must increase from zero and fit the take")
        if not isinstance(order, list) or sorted(order) != sorted(FIXED_ORDER):
            raise ValueError("Expected a permutation of left, torso and right")
        if orders:
            orders.extend([orders[-1]] * (frame - len(orders)))
        orders.append(tuple(order))
    return orders + [orders[-1]] * (count - len(orders))


def ellipse(draw, center, radius, fill):
    x, y = center
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=fill)


def body_layers():
    image = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(image)
    for x in (132, 180):
        draw.rounded_rectangle((x-9, 231, x+10, 269), radius=7, fill=INK)
        draw.rounded_rectangle((x-15, 263, x+14, 274), radius=5, fill=CREAM)
    draw.rounded_rectangle((102, 149, 210, 242), radius=22, fill=INK)
    draw.rounded_rectangle((106, 152, 206, 237), radius=20, fill=TEAL)
    draw.rounded_rectangle((120, 171, 192, 220), radius=10, fill=(46, 103, 111))
    for y in (184, 190, 196):
        draw.line((128, y, 147, y), fill=(136, 196, 177), width=2)
    for x in (167, 174, 181):
        ellipse(draw, (x, 186), 2, CREAM)
    draw.rectangle((144, 136, 168, 150), fill=INK)
    for point in ((114, 227), (197, 226)):
        ellipse(draw, point, 2, INK)
    head = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(head)
    draw.line((176, 76, 182, 59), fill=CREAM, width=3)
    ellipse(draw, (183, 56), 5, AMBER)
    draw.rounded_rectangle((102, 76, 210, 143), radius=24, fill=INK)
    draw.rounded_rectangle((106, 79, 206, 138), radius=21, fill=CREAM)
    draw.rounded_rectangle((115, 93, 197, 126), radius=14, fill=(35, 67, 75))
    for x in (133, 178):
        ellipse(draw, (x, 109), 7, (132, 217, 207))
        ellipse(draw, (x+2, 107), 2, (242, 247, 224))
    for x, y in ((114, 84), (198, 129)):
        ellipse(draw, (x, y), 2, INK)
    return image, head


def body():
    torso, head = body_layers()
    return Image.alpha_composite(torso, head)


def arm(draw, chain, color):
    shoulder, elbow, hand = [tuple(round(n) for n in point) for point in chain]
    draw.line([shoulder, elbow, hand], fill=INK, width=17, joint="curve")
    draw.line([shoulder, elbow], fill=color, width=11)
    draw.line([elbow, hand], fill=CREAM, width=9)
    ellipse(draw, elbow, 8, INK)
    ellipse(draw, elbow, 5, color)
    ellipse(draw, hand, 10, INK)
    ellipse(draw, hand, 7, color)


def mark_apertures(audio, model, directory, seconds, device):
    """Run the verified Mark model on the chosen device for this narration."""
    import sys
    from types import SimpleNamespace

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from factory.backend.avatar import execute, runtime

    runtime.verify_model(model, hashes=True)
    args = SimpleNamespace(input=audio, model=model, seconds=seconds, profile="standard", expression="natural")
    # Avatar Studio writes the normalized PCM and the ORT profiling trace in its job directory.
    with chdir(directory), execute.Monitor(observe_gpu=device == "cuda") as monitor:
        samples = execute.prepare_audio(args)
        times, frames, metrics = execute.inference(args, samples, cpu_only=device == "cpu")
        weights = execute.retarget(args, times, frames)
    jaw = weights[:, execute.CHANNELS.index("jawOpen")]
    np = execute.np
    jaw = np.interp(np.arange(seconds*24)/24, np.arange(len(jaw))/execute.FPS, jaw)
    heights = np.clip(np.rint(1 + 18*jaw), 1, 10).astype(int).tolist()
    return heights, {**metrics, **monitor.state, "model_revision": runtime.REVISION,
                     "jaw_peak": round(float(max(jaw)), 5)}


def verify_mouth(ffmpeg, movie, heights):
    # The center column is cream below a dark speaking slit. Measure its decoded height at every PTS.
    pixels = subprocess.check_output([ffmpeg, "-v", "error", "-i", str(movie), "-an", "-vf",
                                      "crop=2:10:156:128", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    if len(pixels) != len(heights)*60:
        raise ValueError("Incomplete decoded mouth track")
    observed = [sum(sum(pixels[i:i+3]) < 295 for i in range(base, base+60, 6))
                for base in range(0, len(pixels), 60)]
    worst = max(abs(a-b) for a, b in zip(observed, heights))
    if worst > 1 or max(observed) - min(observed) < 2:
        raise ValueError(("Decoded mouth motion differs from Mark", worst, min(observed), max(observed)))
    return {"frames": len(observed), "min_px": min(observed), "max_px": max(observed), "max_error_px": worst}


def compose(torso, chains, order, mouth_height=None, mouth_shape=None):
    frame = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(frame)
    draw.ellipse((85, 270, 226, 280), fill=(15, 30, 40))
    for part in order:
        if part == "torso":
            frame.paste(torso, mask=torso.getchannel("A"))
            if mouth_height is not None:
                draw.rounded_rectangle((145, 128, 167, 127 + mouth_height), radius=mouth_height//2, fill=INK)
            if mouth_shape is not None:
                rhubarb_cues.draw_mouth(draw, mouth_shape, INK, CREAM)
        elif part == "left":
            arm(draw, chains[0], BACK)
        else:
            arm(draw, chains[1], AMBER)
    return frame


def verify(ffmpeg, movie, points, poses, orders):
    selected = [round(i * (len(points)-1) / (len(SEQUENCE)-1)) for i in range(len(SEQUENCE))]
    select = "+".join(f"eq(n,{frame})" for frame in selected)
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", str(movie), "-an", "-vf", f"select='{select}'",
                                   "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    size = 320*320*3
    if len(raw) != len(selected)*size:
        raise ValueError("Missing selected decoded frames")
    head_ref = body().convert("RGB").crop((118, 94, 195, 126))
    original = body()
    maximum_error = 0
    worst_head_mae = 0
    for i, index in enumerate(selected):
        frame = Image.frombytes("RGB", SIZE, raw[i*size:(i+1)*size])
        head = frame.crop((118, 94, 195, 126))
        mae = sum(ImageStat.Stat(ImageChops.difference(head, head_ref)).mean)/3
        worst_head_mae = max(worst_head_mae, mae)
        name = SEQUENCE[i]
        for side, expected in enumerate(poses[name]):
            maximum_error = max(maximum_error, *(math.dist(point, ref) for point, ref in zip(points[index][side], expected)))
        # Coordinates come from the independently authored poses. Both gloves have flat-colored centers.
        left, right = (tuple(chain[-1]) for chain in poses[name])
        for point in (left, right):
            visible = {}
            pigment = original.getpixel(point)
            if pigment[3]:
                visible["torso"] = pigment[:3]
            if math.dist(point, left) <= 5:
                visible["left"] = BACK
            if math.dist(point, right) <= 5:
                visible["right"] = AMBER
            front = next(part for part in reversed(orders[index]) if part in visible)
            if math.dist(frame.getpixel(point), visible[front]) > 31:
                raise ValueError((index, point, frame.getpixel(point), visible[front]))
    if maximum_error > 2.5 or worst_head_mae > 5:
        raise ValueError((maximum_error, worst_head_mae))
    return {"decoded_keyframes": selected, "max_joint_error_px": round(maximum_error, 3),
            "max_head_mean_absolute_rgb_error": round(worst_head_mae, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("landmarks", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--audio", type=Path)
    driver = parser.add_mutually_exclusive_group()
    driver.add_argument("--mark-model", type=Path, help="Drive the mouth from the narration with the local Avatar Studio model")
    driver.add_argument("--rhubarb", type=Path, help="Generate mouth shapes with an operator-provided Rhubarb executable")
    driver.add_argument("--piper-alignment", type=Path, help="Use the phoneme timings from synthesis of this exact WAV")
    parser.add_argument("--mark-device", choices=("cuda", "cpu"), help="Mark inference device (default: cuda)")
    args = parser.parse_args()
    if args.mark_device and not args.mark_model:
        parser.error("--mark-device requires --mark-model")
    if (args.mark_model or args.rhubarb or args.piper_alignment) and not args.audio:
        parser.error("A speech-driven mouth requires --audio")
    data = json.loads(args.landmarks.read_bytes())
    points = data["frames"]
    if tuple(data["canvas"]) != SIZE or data["fps"] != 24 or len(points) not in (120, 360):
        raise ValueError("Use the Beacon rig at 24 fps and 5 or 15 seconds")
    orders = frame_orders(data, len(points))
    if args.output.exists():
        raise FileExistsError(args.output)
    poses = json.loads(Path(__file__).with_name("beacon-poses.json").read_bytes())["authoring"]["shoulder_elbow_hand"]
    torso = body()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        movie = Path(temp)/"beacon.mp4"
        audio = args.audio
        mouth = [None] * len(points)
        shapes = [None] * len(points)
        mark = None
        if audio:
            raw = audio.read_bytes()
            audio_digest = hashlib.sha256(raw).hexdigest()
            audio = Path(temp)/"narration.wav"
            audio.write_bytes(raw)
        if args.rhubarb:
            shapes, phonetic = rhubarb_cues.recognize(args.rhubarb.resolve(), audio, temp, len(points))
        if args.piper_alignment:
            shapes, aligned = piper_cues.read_track(args.piper_alignment, audio, audio_digest, len(points))
        if args.mark_model:
            mouth, mark = mark_apertures(audio.resolve(), args.mark_model.resolve(), temp, len(points)//24,
                                         args.mark_device or "cuda")
            audio = Path(temp)/"audio.wav"
        command = [str(args.ffmpeg), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "320x320",
                   "-r", "24", "-i", "pipe:0"]
        if audio:
            command += ["-i", str(audio), "-map", "0:v", "-map", "1:a", "-af", "apad", "-c:a", "aac"]
        command += ["-t", str(len(points)//24), "-c:v", "libx264", "-threads", "2", "-crf", "17",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(movie)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            try:
                for chains, order, height, shape in zip(points, orders, mouth, shapes):
                    encoder.stdin.write(compose(torso, chains, order, height, shape).tobytes())
                encoder.stdin.close()
                if encoder.wait(timeout=45):
                    raise RuntimeError("FFmpeg failed")
            finally:
                if encoder.poll() is None:
                    encoder.kill()
        result = verify(str(args.ffmpeg), movie, points, poses, orders)
        result.update(seconds=len(points)//24, frames=len(points),
                      landmarks_sha256=hashlib.sha256(args.landmarks.read_bytes()).hexdigest(),
                      mp4_sha256=hashlib.sha256(movie.read_bytes()).hexdigest())
        if args.audio:
            result["input_audio_sha256"] = audio_digest
        if args.rhubarb:
            result["rhubarb"] = phonetic
        if args.piper_alignment:
            result["piper_alignment"] = aligned
            result["piper_alignment"]["shape_track_sha256"] = hashlib.sha256("".join(shapes).encode("ascii")).hexdigest()
        if args.rhubarb or args.piper_alignment:
            result["decoded_shapes"] = rhubarb_cues.verify_shapes(str(args.ffmpeg), movie, shapes)
        if mark:
            result["mark"] = mark
            result["decoded_mouth"] = verify_mouth(str(args.ffmpeg), movie, mouth)
        if os.name == "nt":
            # Windows rename is atomic within this directory and refuses an occupied name.
            movie.rename(args.output)
        else:
            os.link(movie, args.output)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
