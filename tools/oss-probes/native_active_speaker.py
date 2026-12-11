"""Compare a pinned Light-ASD or LR-ASD AVA checkpoint on annotated fixed-face excerpts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

MODELS = {
    "light": {
        "revision": "ed38c232de5efe0261dbd68627c0ade7cdfe14eb",
        "file": "pretrain_AVA_CVPR.model",
        "sha256": "d44bc3ea7baa8e0946fa3921311714a630ed8b90a1928fab0dbe30d918909317",
        "source": {
            "model/Model.py": "1f3ab065c2119e7f49503149e34725c316f902ae",
            "model/Classifier.py": "73c0c52fe9f9c7b09216800ad3bec4c4ae785f1e",
            "model/Encoder.py": "7815a655770edd7457036312c7a5d777321ca5f4",
        },
    },
    "lr": {
        "revision": "1b6dcd2d8fc2895683de6508ec6294ec47d388ca",
        "file": "pretrain_AVA.model",
        "sha256": "85e6c77fc981595234790d1e128ebb60352d37726b2445e0ef8891e2512fe9e3",
        "source": {
            "model/Model.py": "0a201474d82ca8b8efdb14470d55dcf4b7216f1f",
            "model/Classifier.py": "9ebc2bdfaec3aa202375225f0fabd1e8f341fb3b",
            "model/Encoder.py": "252e6a9b918d1a08bc950766ae1f87561d43d817",
        },
    },
}
FPS = 25
SAMPLE_RATE = 16_000
FACE_SIZE = 112
WINDOW_FRAMES = 10
RUN_LENGTHS_S = (1, 2, 3, 4, 5, 6)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_assets(root, model):
    expected = MODELS[model]
    weights = root / expected["file"]
    if digest(weights) != expected["sha256"]:
        raise ValueError(f"{weights.name} does not match the pinned AVA checkpoint")
    for relative, blob in expected["source"].items():
        raw = (root / relative).read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != blob:
            raise ValueError(f"{relative} does not match the pinned upstream code")
    return weights


def ff_decode(ffmpeg, asset, *args):
    command = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", asset, *args, "pipe:1"]
    return subprocess.run(command, capture_output=True, check=True, timeout=30).stdout


def face_frames(np, ffmpeg, asset, box):
    """Approximate the demo crop on a pre-labelled static face track, then center the 112 px input."""
    x, y, width, height = box
    half = max(width, height) / 2
    scale = .40
    padding = int(half * (1 + 2 * scale))
    center_x, center_y = x + width / 2 + padding, y + height / 2 + padding
    left = int(center_x - half * (1 + scale))
    top = int(center_y - half)
    span = int(half * (2 + 2 * scale))
    filters = (f"fps={FPS},format=gray,pad=iw+{2*padding}:ih+{2*padding}:{padding}:{padding}:color=0x6e6e6e,"
               f"crop={span}:{span}:{left}:{top},scale=224:224:flags=bilinear,crop={FACE_SIZE}:{FACE_SIZE}")
    raw = ff_decode(ffmpeg, asset, "-map", "0:v:0", "-an", "-vf", filters, "-pix_fmt", "gray", "-f", "rawvideo")
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, FACE_SIZE, FACE_SIZE)


def infer(np, torch, model, face, mfcc):
    count = min(len(face), len(mfcc) // 4)
    scores = []
    with torch.inference_mode():
        for duration in RUN_LENGTHS_S:
            frames = duration * FPS
            chunks = []
            for start in range(0, count, frames):
                end = min(start + frames, count)
                audio = torch.as_tensor(mfcc[start * 4:end * 4], dtype=torch.float32).unsqueeze(0)
                video = torch.from_numpy(face[start:end].astype(np.float32)).unsqueeze(0)
                chunks.append(model(audio, video)[:, 1].numpy())
            scores.append(np.concatenate(chunks))
    return np.around(np.mean(scores, axis=0), decimals=1)


def score(np, output, labels):
    windows = min(map(len, output)) // WINDOW_FRAMES
    frame_limit = windows * WINDOW_FRAMES
    per_window = np.stack([side[:frame_limit] for side in output]).reshape(len(output), windows, WINDOW_FRAMES)
    window_means = per_window.mean(axis=2).T
    calls = []
    dual = 0
    for values in window_means:
        positive = np.flatnonzero(values >= 0)
        if len(positive) == 1:
            calls.append(int(positive[0]))
        else:
            dual += len(positive) > 1
            calls.append(None)
    counts = {"correct": 0, "wrong": 0, "abstained": 0}
    for index, expected in labels.items():
        value = calls[int(index)]
        counts["correct" if value == expected else "abstained" if value is None else "wrong"] += 1
    return {"windows": windows, "attributed": sum(call is not None for call in calls), "dual_positive": dual,
            "labelled": len(labels), **counts, "calls": calls,
            "mean_logits": [[round(float(value), 2) for value in row] for row in window_means]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--cases", nargs="+", required=True)
    for name in ("source", "assets", "reference", "mfcc", "ffmpeg", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    root = args.source.resolve()
    weights = verify_assets(root, args.model)
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    sys.path[0:0] = [str(root), str(args.mfcc.resolve())]
    import numpy as np
    import torch
    from model.Model import ASD_Model
    from python_speech_features import mfcc

    class CpuInference(torch.nn.Module):
        def __init__(self):
            super().__init__()
            # Match the released checkpoint keys without importing the demo's CUDA-only training wrapper.
            self.model = ASD_Model()
            self.lossAV = torch.nn.Module()
            self.lossAV.FC = torch.nn.Linear(128, 2)

        def forward(self, audio, video):
            embedding, _ = self.model(audio, video)
            return self.lossAV.FC(embedding)

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    start = time.perf_counter()
    model = CpuInference().eval()
    state = torch.load(weights, map_location="cpu", weights_only=True)
    state = {key: value for key, value in state.items() if not key.startswith("lossV.")}
    model.load_state_dict(state, strict=True)
    receipt = {"model": args.model, "model_revision": MODELS[args.model]["revision"],
               "checkpoint_sha256": digest(weights), "torch": torch.__version__, "torch_threads": torch.get_num_threads(),
               "device": next(model.parameters()).device.type, "model_load_s": round(time.perf_counter() - start, 3),
               "reference_sha256": digest(args.reference), "cases": {}}
    reference = json.loads(args.reference.read_text(encoding="utf-8"))["sources"]
    for case in args.cases:
        known = reference[case]
        asset = args.assets / f"{case}-trial.mp4"
        if digest(asset) != known["sha256"]:
            raise ValueError(f"Unexpected bytes for {asset.name}")
        audio = np.frombuffer(ff_decode(args.ffmpeg, asset, "-map", "0:a:0", "-vn", "-ac", "1",
                                        "-ar", str(SAMPLE_RATE), "-f", "s16le"), dtype="<i2")
        tracks = [face_frames(np, args.ffmpeg, asset, box) for box in known["boxes"]]
        delay = 12 * SAMPLE_RATE // 10
        variants = {"original": audio, "muted": np.zeros_like(audio),
                    "audio_delayed_1200ms": np.pad(audio[:-delay], (delay, 0))}
        rows = {}
        for name, waveform in variants.items():
            started = time.perf_counter()
            features = mfcc(waveform, SAMPLE_RATE, numcep=13, winlen=.025, winstep=.01)
            output = [infer(np, torch, model, face, features) for face in tracks]
            row = score(np, output, known["label_windows"])
            rows[name] = {**row, "inference_and_mfcc_s": round(time.perf_counter() - started, 3)}
            print(case, name, row["correct"], row["wrong"], row["abstained"], row["dual_positive"], flush=True)
        receipt["cases"][case] = {"asset_sha256": known["sha256"], "open_shorts": known["raw"], "inference": rows}
        args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
