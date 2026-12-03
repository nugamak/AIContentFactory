"""Phonetic mouth cues for the authored Beacon fixture."""
import bisect
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import time
import wave

# Width and height in Beacon's 320-pixel canvas. Each silhouette is authored for this rig.
MOUTHS = {"X": (12, 1), "A": (22, 2), "B": (24, 4), "C": (20, 7),
          "D": (24, 10), "E": (14, 8), "F": (8, 6)}


def centiseconds(value):
    ticks = Decimal(str(value)) * 100
    if not ticks.is_finite() or ticks < 0 or ticks != ticks.to_integral_value():
        raise ValueError("Invalid Rhubarb timestamp")
    return int(ticks)


def sample_track(document, samples, rate, count, fps=24):
    duration = centiseconds(document["metadata"]["duration"])
    # The exporter truncates the audio clock to whole centiseconds.
    if abs(duration * rate - samples * 100) >= rate or samples * fps > count * rate:
        raise ValueError("Rhubarb audio duration differs from the take")
    ends, values = [], []
    for cue in document["mouthCues"]:
        start, end = centiseconds(cue["start"]), centiseconds(cue["end"])
        shape = cue["value"]
        if start != (ends[-1] if ends else 0) or end <= start or end > duration or shape not in MOUTHS:
            raise ValueError("Invalid Rhubarb cue sequence")
        ends.append(end)
        values.append(shape)
    if not ends or ends[-1] != duration:
        raise ValueError("Incomplete Rhubarb cue sequence")
    # Compare PTS on the integer 1/(fps*100) clock. Frames after the WAV rest at X.
    frame_boundaries = [end * fps for end in ends]
    padded = [*values, "X"]
    return [padded[bisect.bisect_right(frame_boundaries, frame * 100)] for frame in range(count)]


def recognize(binary, audio, directory, count):
    with wave.open(str(audio), "rb") as wav:
        samples, rate = wav.getnframes(), wav.getframerate()
        if wav.getsampwidth() != 2 or wav.getnchannels() not in (1, 2) or not 0 < 24*samples <= count*rate:
            raise ValueError("Supply 16-bit mono or stereo PCM that fits the video")
    output = Path(directory).resolve()/"mouth-cues.json"
    started = time.monotonic()
    subprocess.run([str(binary), "-r", "phonetic", "--threads", "1", "--extendedShapes", "X", "-f", "json",
                    "-q", "-o", str(output), str(audio.resolve())], check=True, timeout=90)
    document = json.loads(output.read_bytes(), parse_float=Decimal)
    shapes = sample_track(document, samples, rate, count)
    return shapes, {"recognizer": "phonetic", "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                    "analysis_s": round(time.monotonic()-started, 3), "cue_count": len(document["mouthCues"]),
                    "shape_track_sha256": hashlib.sha256("".join(shapes).encode("ascii")).hexdigest(),
                    "frames_by_shape": {shape: shapes.count(shape) for shape in MOUTHS}}


def draw_mouth(draw, shape, ink, teeth):
    width, height = MOUTHS[shape]
    x = 156 - width//2
    box = (x, 128, x+width-1, 127+height)
    if shape in ("E", "F"):
        draw.ellipse(box, fill=ink)
    else:
        draw.rounded_rectangle(box, radius=height//3, fill=ink)
    if shape == "B":
        draw.line((x+3, 129, x+width-4, 129), fill=teeth)


def verify_shapes(ffmpeg, movie, shapes):
    # The exposed cream chin contains a single dark silhouette inside this 32x10 box.
    rgb = subprocess.check_output([ffmpeg, "-v", "error", "-i", str(movie), "-an", "-vf", "crop=32:10:140:128",
                                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    size = 32*10*3
    if len(rgb) != len(shapes)*size:
        raise ValueError("Incomplete decoded mouth track")
    max_error = 0
    for index, shape in enumerate(shapes):
        frame = rgb[index*size:(index+1)*size]
        pixels = [i for i in range(32*10) if sum(frame[3*i:3*i+3]) < 295]
        if not pixels:
            raise ValueError(("Empty mouth silhouette", index))
        xs = [i % 32 for i in pixels]
        width, height = max(xs)-min(xs)+1, pixels[-1]//32-pixels[0]//32+1
        wanted_w, wanted_h = MOUTHS[shape]
        error = max(abs(width-wanted_w), abs(height-wanted_h))
        if error > 1:
            raise ValueError(("Decoded mouth differs from its cue", index, shape, width, height))
        max_error = max(max_error, error)
    return {"frames": len(shapes), "max_size_error_px": max_error}
