"""Exercise two pinned MoneyPrinterTurbo subtitle functions on the words of a real SRT file."""
import argparse
import ast
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def load_helpers(source):
    raw = source.read_bytes()
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != "59210fa1a665d40472d442f276977b387722c56d":
        raise ValueError("Expected the pinned upstream app/services/video.py")
    names = {"_get_subtitle_spring_scale", "_scale_subtitle_frame_on_canvas"}
    constants = {"_MIN_SUBTITLE_SPRING_SCALE", "_MAX_SUBTITLE_SPRING_SCALE", "_SUBTITLE_SPRING_DURATION_SECONDS"}
    selected = []
    for node in ast.parse(raw).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            selected.append(node)
        if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in constants):
            selected.append(node)
    scope = {"math": math, "np": np, "Image": Image}
    exec(compile(ast.Module(selected, []), str(source), "exec"), scope)
    return scope


def measure(source, srt, font_path):
    helpers = load_helpers(source)
    font = ImageFont.truetype(str(font_path), 28)
    measurements = []
    # Factory SRT uses one text line per numbered cue.
    for block in srt.read_text(encoding="utf-8-sig").strip().split("\n\n"):
        number, timing, text = block.split("\n")
        if not number.isdigit() or " --> " not in timing:
            raise ValueError("Expected a numbered single-line SRT cue")
        width = math.ceil(font.getlength(text)) + 48
        image = Image.new("L", (width, 80))
        ImageDraw.Draw(image).text((width // 2, 40), text, font=font, anchor="mm", fill=255)
        mask_bytes = np.asarray(image)
        mask = mask_bytes.astype(np.float32) / 255
        color = np.repeat(mask_bytes[:, :, None], 3, axis=2)
        counts = []
        largest_error = 0
        for frame in range(7):
            scale = helpers["_get_subtitle_spring_scale"](frame / 30, helpers["_SUBTITLE_SPRING_DURATION_SECONDS"])
            scaled = helpers["_scale_subtitle_frame_on_canvas"](color, scale)
            alpha = helpers["_scale_subtitle_frame_on_canvas"](mask, scale)
            if scaled.shape != color.shape or alpha.shape != mask.shape:
                raise ValueError("Caption canvas size changed")
            error = np.abs(scaled[:, :, 0].astype(int) - np.rint(255 * alpha).astype(int))
            largest_error = max(largest_error, int(error.max()))
            counts.append(int((alpha > .1).sum()))
        if largest_error > 1 or counts[-1] != int((mask > .1).sum()):
            raise ValueError("Color and mask drift or the subtitle did not recover its size")
        measurements.append({"cue": int(number), "pixels_above_10pct_alpha": counts,
                             "color_mask_max_difference_8bit": largest_error})
    return measurements


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("upstream_video_module", "srt", "font"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.upstream_video_module, args.srt, args.font), indent=2))
