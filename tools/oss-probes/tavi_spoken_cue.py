"""Render a captioned Tavi speech trial with a unilateral wink timed to a selected word."""
import argparse
from contextlib import chdir
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from factory.backend.avatar import execute, execute_tavi, runtime
from tavi_wink_control import eye_areas


def cue_weights(weights, mapping, side, frame):
    # Preserve the calibrated speech mapping outside the 12-frame action.
    blink = "eyeBlink" + side.title()
    wide = "eyeWide" + side.title()
    column = execute.CHANNELS.index(blink)
    weights[:, column] *= mapping["channels"][blink] / .99
    mapping["channels"][blink] = .99
    envelope = np.interp(np.arange(len(weights)) - frame, [0, 3, 6, 12], [0, 1, 1, 0], left=0, right=0)
    weights[:, column] += envelope * (1 - weights[:, column])
    weights[:, execute.CHANNELS.index(wide)] *= 1 - envelope


def check_eyes(movie, encoder, side, frame, count):
    # Standard Tavi is 540 px wide. Match the rig control's square 256 px eye coordinates.
    raw = subprocess.check_output([encoder, "-v", "error", "-i", movie, "-map", "0:v:0", "-an",
                                   "-vf", "scale=256:-1,crop=256:256:0:92:exact=1", "-f", "rawvideo",
                                   "-pix_fmt", "rgb24", "-"], timeout=45)
    frames = np.frombuffer(raw, np.uint8).reshape(count, 256, 256, 3)
    eyes = np.array([eye_areas(image) for image in frames])
    selected = 1 if side == "right" else 0
    other = 1-selected
    before = eyes[frame]
    hold = eyes[frame+3:frame+7]
    reopened = eyes[frame+12]
    if (before[selected] < 80 or hold[:,selected].max() > .15*before[selected]
            or hold[:,other].min() < .70*before[other] or reopened[selected] < .70*before[selected]):
        raise ValueError(f"Wink not recovered from decoded eyes: {before}, {hold}, {reopened}")
    return {"before":before.tolist(), "hold":hold.tolist(), "reopened":reopened.tolist()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("speech", type=Path, help="directory produced by rhvoice_slt.py")
    parser.add_argument("line", choices=["line", *[f"en-{n}" for n in range(1,6)]])
    parser.add_argument("output", type=Path)
    parser.add_argument("--word", type=int, required=True, help="one-based word number to cue")
    parser.add_argument("--side", choices=["left","right"], required=True, help="side as viewed on screen")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--seconds", choices=[5,15], type=int, default=5)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new directory")
    root = args.speech.resolve()
    source = json.loads((root / "receipt.json").read_bytes())
    if source["voice"] != "Slt":
        parser.error("Expected the SLT trial receipt")
    row = source["samples"][args.line]
    audio, captions = root / (args.line + ".wav"), root / (args.line + ".vtt")
    for path, key in [(audio, "wav_sha256"), (captions, "vtt_sha256")]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != row[key]:
            raise ValueError(f"Changed input {path.name}")
    if not 1 <= args.word <= len(row["word_starts"]):
        parser.error("Word number is outside this line")
    sample = row["word_starts"][args.word-1][2]
    frame = round(sample * execute.FPS / row["sample_rate"])
    if not 0 <= frame < args.seconds * execute.FPS - 12:
        parser.error("The full wink must fit in the take")
    encoder = args.ffmpeg.resolve()
    args.output = args.output.resolve()
    model = args.model.resolve()
    runtime.verify_model(model, hashes=True)
    recipe = {"mark_revision":runtime.REVISION, "rig":"tavi/1", "seconds":args.seconds, "side":args.side,
              "word":args.word, "sample":sample, "start_frame":frame, "source_wav":row["wav_sha256"],
              "source_vtt":row["vtt_sha256"]}
    recipe_digest = hashlib.sha256(json.dumps(recipe,sort_keys=True).encode()).hexdigest()
    render_args = SimpleNamespace(model=model, input=audio, ffmpeg=encoder, seconds=args.seconds, profile="standard",
                                  expression="natural", recipe_sha256=recipe_digest)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        stage = Path(temp) / "take"
        stage.mkdir()
        with chdir(temp), execute.Monitor(observe_gpu=False) as monitor:
            samples = execute.prepare_audio(render_args)
            times, frames, metrics = execute.inference(render_args, samples, cpu_only=True)
            weights = execute.retarget(render_args, times, frames)
            geometry, mapping = execute_tavi.tavi_assets()
            cue_weights(weights, mapping, args.side, frame)
            execute_tavi.render(render_args, weights, geometry, mapping)
            movie = stage / "tavi.mp4"
            subprocess.run([encoder, "-v", "error", "-i", "avatar.mp4", "-i", audio, "-i", captions,
                            "-map", "0:v:0", "-map", "1:a:0", "-map", "2:s:0", "-c:v", "copy", "-c:a", "aac",
                            "-ar", "48000", "-b:a", "128k", "-af", "apad", "-c:s", "mov_text", "-metadata:s:s:0",
                            "language=eng", "-disposition:s:0", "default", "-t", str(args.seconds),
                            "-movflags", "+faststart", movie], check=True, timeout=60)
        areas = check_eyes(movie, encoder, args.side, frame, args.seconds * execute.FPS)
        receipt = {"recipe":recipe, "eye_areas_left_right_px":areas, "mark":{**metrics, **monitor.state},
                   "jaw_peak":float(weights[:, execute.CHANNELS.index("jawOpen")].max()),
                   "mp4_sha256":hashlib.sha256(movie.read_bytes()).hexdigest()}
        (stage/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n", encoding="utf-8")
        stage.rename(args.output)


if __name__ == "__main__":
    main()
