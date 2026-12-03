"""Compare pinned consonant targets on the fitted portrait and count their phones in actual takes."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np

from makehuman_mouth import oral_geometry, read_asset
from makehuman_speech import ORIGIN, TARGETS, pinned_text, portrait_geometry
from piper_cues import read_track


CANDIDATES = {
    "FF": ("e60a906d48eb2cbe817b5ba6c0f4310e9f23a992", ("f", "v")),
    "TH": ("3105ce6bf0e3f76820934955567ade24d3a117c8", ("θ", "ð")),
    "DD": ("83dfb01e2679a4977c34ed461583bda46239f192", ("t", "d")),
    "nn": ("8646edc27fd0ba89ca4b9a13810617d8676454c2", ("n",)),
}


def largest_mm(displacement_m):
    return round(float(np.linalg.norm(displacement_m, axis=1).max() * 1000), 4)


def compare(directory, recordings):
    _, _, _, face, base, original = portrait_geometry(directory)
    baseline = original[list(TARGETS).index("B")]
    displacements = [baseline]
    for name, (blob, _) in CANDIDATES.items():
        rows = np.loadtxt(pinned_text(directory / f"viseme_{name}.target", blob))
        delta = np.zeros_like(baseline)
        delta[rows[:, 0].astype(int)] = rows[:, 1:]
        displacements.append(delta)
    teeth, _, _, _, arches = oral_geometry("teeth_base", base, displacements, ORIGIN)
    tongue, _, _, _, tongues = oral_geometry("tongue01", base, displacements, ORIGIN)
    bindings = np.loadtxt(read_asset("teeth_base.mhclo").decode().split("\nverts 0\n")[1].splitlines())[:, :3]
    lower = np.all((bindings >= 14992) & (bindings < 15060), axis=1)
    upper = np.all((bindings >= 15060) & (bindings <= 15127), axis=1)
    if lower.sum() != 1884 or upper.sum() != 1984 or not np.all(lower | upper):
        raise ValueError("Unexpected hm08 dental bindings")
    neutral = teeth[lower]
    centred = neutral - neutral.mean(axis=0)
    poses = {}
    for index, name in enumerate(("I", *CANDIDATES)):
        moved = neutral + arches[index][lower]
        # Fit a rigid lower jaw. Measure the tongue movement left after applying its rotation and translation.
        left, _, right = np.linalg.svd(centred.T @ (moved - moved.mean(axis=0)))
        correction = np.diag([1., 1., np.linalg.det(left @ right)])
        rotation = left @ correction @ right
        predicted = (tongue - neutral.mean(axis=0)) @ rotation + moved.mean(axis=0)
        poses[name] = {
            "upper_teeth_max_mm": largest_mm(arches[index][upper]),
            "lower_teeth_max_mm": largest_mm(arches[index][lower]),
            "tongue_max_mm": largest_mm(tongues[index]),
            "tongue_residual_from_rigid_lower_jaw_max_mm": largest_mm(tongue + tongues[index] - predicted),
            "face_max_difference_from_I_mm": largest_mm((displacements[index] - baseline)[face] / 10),
        }
    counts = {}
    for folder in recordings:
        wav, timing = folder / "narration.wav", folder / "narration.alignment.json"
        digest = hashlib.sha256(wav.read_bytes()).hexdigest()
        _, track = read_track(timing, wav, digest, 360)
        events = Counter(phone for phone, length in json.loads(timing.read_bytes())["phonemes"] if length > 0)
        counts[track["voice"]] = {"wav_sha256": digest, "alignment_sha256": track["alignment_sha256"],
                                  "positive_duration_events": {name: sum(events[p] for p in phones)
                                                              for name, (_, phones) in CANDIDATES.items()}}
    return {"poses": poses, "recordings": counts,
            "DD_nn_tongue_max_difference_mm": largest_mm(tongues[-2] - tongues[-1]),
            "DD_nn_face_max_difference_mm": largest_mm((displacements[-2] - displacements[-1])[face] / 10)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("recordings", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(compare(args.assets, args.recordings), indent=2))
