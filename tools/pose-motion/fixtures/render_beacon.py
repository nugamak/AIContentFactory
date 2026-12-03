"""Render and check the original Beacon layered fixture using Factory gesture landmarks."""
import argparse
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

SIZE = (320, 320)
BG = (20, 38, 49)
INK = (24, 50, 59)
TEAL = (75, 156, 153)
CREAM = (246, 224, 172)
AMBER = (242, 157, 69)
BACK = (108, 157, 196)
SEQUENCE = ("rest", "back", "back", "both", "both", "front", "front", "rest")


def ellipse(draw, center, radius, fill):
    x, y = center
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=fill)


def body():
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
    draw.line((176, 76, 182, 59), fill=CREAM, width=3)
    ellipse(draw, (183, 56), 5, AMBER)
    draw.rounded_rectangle((102, 76, 210, 143), radius=24, fill=INK)
    draw.rounded_rectangle((106, 79, 206, 138), radius=21, fill=CREAM)
    draw.rounded_rectangle((115, 93, 197, 126), radius=14, fill=(35, 67, 75))
    for x in (133, 178):
        ellipse(draw, (x, 109), 7, (132, 217, 207))
        ellipse(draw, (x+2, 107), 2, (242, 247, 224))
    for x, y in ((114, 84), (198, 129), (114, 227), (197, 226)):
        ellipse(draw, (x, y), 2, INK)
    return image


def arm(draw, chain, color):
    shoulder, elbow, hand = [tuple(round(n) for n in point) for point in chain]
    draw.line([shoulder, elbow, hand], fill=INK, width=17, joint="curve")
    draw.line([shoulder, elbow], fill=color, width=11)
    draw.line([elbow, hand], fill=CREAM, width=9)
    ellipse(draw, elbow, 8, INK)
    ellipse(draw, elbow, 5, color)
    ellipse(draw, hand, 10, INK)
    ellipse(draw, hand, 7, color)


def compose(torso, chains):
    frame = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(frame)
    draw.ellipse((85, 270, 226, 280), fill=(15, 30, 40))
    arm(draw, chains[0], BACK)
    frame.paste(torso, mask=torso.getchannel("A"))
    arm(draw, chains[1], AMBER)
    return frame


def verify(ffmpeg, movie, points, poses):
    selected = [round(i * (len(points)-1) / (len(SEQUENCE)-1)) for i in range(len(SEQUENCE))]
    select = "+".join(f"eq(n,{frame})" for frame in selected)
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", str(movie), "-an", "-vf", f"select='{select}'",
                                   "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    size = 320*320*3
    if len(raw) != len(selected)*size:
        raise ValueError("Missing selected decoded frames")
    head_ref = body().convert("RGB").crop((118, 94, 195, 126))
    torso_pixel = body().getpixel((158, 209))[:3]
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
        rear_point = tuple(poses[name][0][-1])
        front_point = tuple(poses[name][1][-1])
        expected_rear = AMBER if name == "both" else (torso_pixel if name == "back" else BACK)
        for point, color in [(rear_point, expected_rear), (front_point, AMBER)]:
            if math.dist(frame.getpixel(point), color) > 31:
                raise ValueError((index, point, frame.getpixel(point), color))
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
    args = parser.parse_args()
    data = json.loads(args.landmarks.read_bytes())
    points = data["frames"]
    if tuple(data["canvas"]) != SIZE or data["fps"] != 24 or len(points) not in (120, 360):
        raise ValueError("Use the Beacon rig at 24 fps and 5 or 15 seconds")
    if args.output.exists():
        raise FileExistsError(args.output)
    poses = json.loads(Path(__file__).with_name("beacon-poses.json").read_bytes())["authoring"]["shoulder_elbow_hand"]
    torso = body()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        movie = Path(temp)/"beacon.mp4"
        command = [str(args.ffmpeg), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "320x320",
                   "-r", "24", "-i", "pipe:0"]
        if args.audio:
            command += ["-i", str(args.audio), "-map", "0:v", "-map", "1:a", "-af", "apad", "-c:a", "aac"]
        command += ["-t", str(len(points)//24), "-c:v", "libx264", "-threads", "2", "-crf", "17",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(movie)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            try:
                for chains in points:
                    encoder.stdin.write(compose(torso, chains).tobytes())
                encoder.stdin.close()
                if encoder.wait(timeout=45):
                    raise RuntimeError("FFmpeg failed")
            finally:
                if encoder.poll() is None:
                    encoder.kill()
        result = verify(str(args.ffmpeg), movie, points, poses)
        result.update(seconds=len(points)//24, frames=len(points),
                      landmarks_sha256=hashlib.sha256(args.landmarks.read_bytes()).hexdigest(),
                      mp4_sha256=hashlib.sha256(movie.read_bytes()).hexdigest())
        if args.audio:
            result["input_audio_sha256"] = hashlib.sha256(args.audio.read_bytes()).hexdigest()
        os.link(movie, args.output)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
