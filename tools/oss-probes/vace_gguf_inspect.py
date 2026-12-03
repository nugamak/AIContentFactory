"""Inspect a square Beacon VACE shot and track the face and antenna across the decoded video."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw


def eye_centers(frame):
    red, green, blue = frame.astype(np.int16).transpose(2, 0, 1)
    cyan = ((green > 160) & (blue > 150) & (green + blue > 2 * red + 55) & (abs(green - blue) < 65))
    _, _, boxes, centers = cv2.connectedComponentsWithStats(cyan.astype("uint8"))
    candidates = []
    for (_, _, width, height, area), center in zip(boxes[1:], centers[1:]):
        if 28 < area < 1800 and 0.65 <= width / height <= 1.55 and 32 < center[1] < 180:
            candidates.append((center, area))
    # This fixture stays frontal and centered. Exclude side highlights in the flashing background.
    pairs = [(min(a[1], b[1]), a[0], b[0]) for a in candidates for b in candidates
             if 43 < a[0][0] < 120 and 135 < b[0][0] < 205 and abs(a[0][1] - b[0][1]) < 40
             and min(a[1], b[1]) / max(a[1], b[1]) > 0.55]
    if not pairs:
        return None
    _, left, right = max(pairs, key=lambda pair: pair[0])
    return left, right


def antenna_center(frame, eyes):
    max_y = (eyes[0][1] + eyes[1][1]) / 2 - 25 if eyes is not None else 110
    red, green, blue = frame.astype(np.int16).transpose(2, 0, 1)
    orange = (red > 145) & (red > green + 22) & (green > blue + 28)
    _, _, boxes, centers = cv2.connectedComponentsWithStats(orange.astype("uint8"))
    candidates = [(area, center) for (_, _, w, h, area), center in zip(boxes[1:], centers[1:])
                  if 18 <= area <= 900 and 0.5 <= w / h <= 2 and center[1] < max_y]
    if candidates:
        _, center = max(candidates, key=lambda match: match[0])
        return center
    return None


def inspect(video, ffmpeg, expected_frames):
    ffprobe = ffmpeg.with_name("ffprobe" + ffmpeg.suffix)
    streams = json.loads(subprocess.check_output(
        [ffprobe, "-v", "error", "-count_frames", "-show_entries",
         "stream=codec_type,width,height,avg_frame_rate,nb_read_frames,duration", "-of", "json", video], timeout=30,
    ))["streams"]
    if (len(streams) != 1 or streams[0]["codec_type"] != "video" or streams[0]["avg_frame_rate"] != "8/1"
            or int(streams[0]["nb_read_frames"]) != expected_frames or (streams[0]["width"], streams[0]["height"]) != (256, 256)
            or abs(float(streams[0]["duration"]) - expected_frames / 8) > 0.001):
        raise ValueError("Unexpected qualification video stream")
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", video, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    frames = np.frombuffer(raw, np.uint8).reshape(expected_frames, 256, 256, 3)
    deltas = np.abs(np.diff(frames.astype("int16"), axis=0)).mean(axis=(1, 2, 3))
    eyes = [eye_centers(frame) for frame in frames]
    antennae = [antenna_center(frame, pair) for frame, pair in zip(frames, eyes)]
    angles = []
    for pair in eyes:
        if pair is None:
            angles.append(None)
        else:
            dx, dy = pair[1] - pair[0]
            angles.append(round(float(np.degrees(np.arctan2(dy, dx))), 2))
    result = {
        "mp4_sha256": hashlib.sha256(video.read_bytes()).hexdigest(), "stream": streams[0],
        "distinct_decoded_frames": len({hashlib.sha256(frame).digest() for frame in frames}),
        "decoded_rgb_sha256": hashlib.sha256(raw).hexdigest(),
        "frame_rgb_mean_std_min": round(float(frames.mean(3).std((1, 2)).min()), 4),
        "adjacent_mean_absolute_rgb_change_range": [round(float(deltas.min()), 4), round(float(deltas.max()), 4)],
        "top_left_32px_max_adjacent_mean_rgb_change": round(float(
            np.abs(np.diff(frames[:, :32, :32].astype("int16"), axis=0)).mean(axis=(1, 2, 3)).max()), 4),
        "first_last_mean_absolute_rgb_change": round(float(np.abs(frames[0].astype("int16") - frames[-1]).mean()), 4),
        "eye_center_distance_px": [round(float(np.linalg.norm(pair[0] - pair[1])), 2) if pair is not None else None for pair in eyes],
        "eye_line_angle_degrees": angles,
        "antenna_center_xy_px": [tip.round(2).tolist() if tip is not None else None for tip in antennae],
        "antenna_offset_from_eye_midpoint_px": [
            (tip - (pair[0] + pair[1]) / 2).round(2).tolist() if tip is not None and pair is not None else None
            for tip, pair in zip(antennae, eyes)],
    }
    return result, frames


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--reference", type=Path, help="original portrait to include in a contact sheet")
    parser.add_argument("--sheet", type=Path, help="new JPEG contact sheet")
    parser.add_argument("--frames", type=int, choices=(17, 41, 121), default=17)
    args = parser.parse_args()
    result, frames = inspect(args.video, args.ffmpeg, args.frames)
    if args.sheet:
        if not args.reference:
            parser.error("--sheet requires --reference")
        indices = range(0, args.frames, (args.frames - 1) // 4)
        with Image.open(args.reference) as ref:
            images = [ref.convert("RGB").resize((256, 256))] + [Image.fromarray(frames[i]) for i in indices]
        sheet = Image.new("RGB", (768, 568), (18, 28, 32))
        draw = ImageDraw.Draw(sheet)
        labels = ["Reference"] + [f"{i / 8:.2f} s" for i in indices]
        for i, (frame, label) in enumerate(zip(images, labels)):
            x, y = (i % 3) * 256, (i // 3) * 284
            sheet.paste(frame, (x, y))
            draw.text((x + 10, y + 261), label, fill=(245, 244, 238))
        with args.sheet.open("xb") as destination:
            sheet.save(destination, format="JPEG", quality=92)
    print(json.dumps(result, indent=2))
