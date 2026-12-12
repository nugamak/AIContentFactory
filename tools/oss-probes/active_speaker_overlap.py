"""Replay MediaPipe, Norfair and LR-ASD on an annotated two-person overlap control."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import time


FPS = 25
RATE = 16_000
WINDOW = 10
MODEL_SHA = "3698b18f063835bc609069ef052228fbe86d9c9a6dc8dcb7c7c2d69aed2b181b"
ASD_PROBE_SHA = "12650acd8bc1a4564b7510efb8eba6f94ad4ab7e058e69a34eae9ad6403cce0b"
OPENSHORTS_SHA = "c67dc079f788c0c555ca829df3a34d2f9d1c8d12f83aa318157dfd9450188595"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def representatives(fixtures):
    pictures = {}
    for clip in fixtures["clips"].values():
        pictures.setdefault(clip["picture_key"], clip)
    return pictures


def asset_for(args, clip):
    asset = args.fixtures.parent / clip["file"]
    if digest(asset) != clip["sha256"]:
        raise ValueError(f"{asset.name} differs from the frozen fixture")
    return asset


def detect(args):
    import cv2
    import mediapipe as mp

    if digest(args.model) != MODEL_SHA:
        raise ValueError("Unexpected BlazeFace model")
    cv2.setNumThreads(2)
    fixtures = read(args.fixtures)
    options = mp.tasks.vision.FaceDetectorOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path=str(args.model),
            delegate=mp.tasks.BaseOptions.Delegate.CPU,
        ),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        min_detection_confidence=.50,
    )
    observations = {}
    for key, clip in representatives(fixtures).items():
        cap = cv2.VideoCapture(str(asset_for(args, clip)))
        frame_rate = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or abs(frame_rate - FPS) > .01:
            cap.release()
            raise ValueError(f"An exact {FPS} fps picture is required for {key}")
        rows = []
        try:
            with mp.tasks.vision.FaceDetector.create_from_options(options) as detector:
                for frame in range(fixtures["frames"]):
                    ok, picture = cap.read()
                    if not ok:
                        raise ValueError(f"{key} ended at frame {frame}")
                    rgb = cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)
                    result = detector.detect_for_video(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), frame * (1000 // FPS),
                    )
                    rows.append([
                        {
                            "box": [box.origin_x, box.origin_y, box.width, box.height],
                            "confidence": round(item.categories[0].score, 4),
                        }
                        for item in result.detections
                        for box in (item.bounding_box,)
                    ])
        finally:
            cap.release()
        observations[key] = rows
    write(args.output, {
        "fixtures_sha256": digest(args.fixtures), "model_sha256": MODEL_SHA,
        "mediapipe": mp.__version__, "fps": FPS, "pictures": observations,
    })


def track(args):
    import numpy as np
    from norfair import Detection, Tracker

    fixtures = read(args.fixtures)
    observed = read(args.detections)
    if observed["fixtures_sha256"] != digest(args.fixtures):
        raise ValueError("Detections are for another fixture generation")
    tracked = {}
    split = fixtures["split_x"]
    for key, frames in observed["pictures"].items():
        tracker = Tracker(distance_function="iou", distance_threshold=.70, initialization_delay=1,
                          hit_counter_max=4, past_detections_length=4)
        observations = []
        for index, frame in enumerate(frames):
            detections = []
            for item in frame:
                x, y, w, h = item["box"]
                detections.append(Detection(
                    np.array([[x, y], [x + w, y + h]], dtype=float),
                    scores=np.full(2, item["confidence"]), data={"frame": index, "box": item["box"]},
                ))
            associated = tracker.update(detections=detections)
            sides = ([], [])
            for entry in associated:
                buffered = entry.last_detection.data
                if buffered["frame"] != index:
                    continue
                x, y, w, h = buffered["box"]
                if min(w, h) < 24 or x < 0 or y < 0 or x + w > 426 or y + h > 240:
                    continue
                side = int(x + w * .5 >= split)
                sides[side].append({"id": entry.id, "box": buffered["box"]})
            selected = [side[0] if len(side) == 1 else None for side in sides]
            observations.append({
                "selected": selected, "detected_count": len(detections),
                "predicted_only_count": sum(entry.last_detection.data["frame"] != index for entry in associated),
            })
        tracked[key] = observations
    write(args.output, {
        "fixtures_sha256": digest(args.fixtures), "detections_sha256": digest(args.detections),
        "configuration": {"distance_function": "iou", "distance_threshold": .70, "initialization_delay": 1,
                          "hit_counter_max": 4},
        "pictures": tracked,
    })


def face_input(cv, np, frame, box):
    x, y, width, height = box
    half = max(width, height) / 2
    span = int(2.8 * half)
    left = int(x + width / 2 - 1.4 * half)
    top = int(y + height / 2 - half)
    padding = span
    padded = np.pad(frame, padding, mode="constant", constant_values=110)
    crop = padded[top + padding:top + padding + span, left + padding:left + padding + span]
    return cv.resize(crop, (224, 224), interpolation=cv.INTER_LINEAR)[56:168, 56:168]


def crop_tracks(cv, np, pinned, ffmpeg, asset, info):
    raw = pinned["ff_decode"](ffmpeg, asset, "-map", "0:v:0", "-an", "-pix_fmt", "gray", "-f", "rawvideo")
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 240, 426)
    if len(frames) != len(info):
        raise ValueError("Video clock and tracked boxes differ")
    tracks = []
    for side in (0, 1):
        current = [row["selected"][side] for row in info]
        indices = np.flatnonzero([entry is not None for entry in current])
        if not len(indices):
            raise ValueError("No current face evidence for one side of the control")
        # Fill context frames with the nearest available crop. They cannot qualify a window as fresh.
        tracks.append(np.stack([
            face_input(cv, np, image, current[indices[np.argmin(abs(indices - index))]]["box"])
            for index, image in enumerate(frames)
        ]))
    return tracks


def annotation(clip, start):
    end = start + WINDOW
    return next((speakers for left, right, speakers in clip["labels"] if left <= start and end <= right), None)


def window_geometry(info, start):
    pair_ids = [
        tuple(entry["id"] for entry in row["selected"])
        for row in info[start:start + WINDOW]
        if row["detected_count"] == 2 and all(row["selected"])
    ]
    return len(pair_ids) >= 8 and len(set(pair_ids)) == 1


def tally(rows, key):
    counts = Counter()
    for row in rows:
        truth = row["active_source_passages"]
        call = row[key]
        if truth is None:
            counts["unlabelled"] += 1
        elif len(truth) == 1:
            counts["solo_wide" if call is None else "solo_correct" if call in truth else "solo_wrong"] += 1
        elif len(truth) == 2:
            counts["overlap_wide" if call is None else "overlap_false_close"] += 1
        else:
            counts["mute_wide" if call is None else "mute_false_close"] += 1
    return dict(counts)


def load_lr(args, pinned, torch):
    path = args.source.resolve()
    weights = pinned["verify_assets"](path, "lr")
    sys.path[0:0] = [str(path), str(args.mfcc.resolve())]
    from model.Model import ASD_Model

    class CpuInference(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.model = ASD_Model()
            self.lossAV = torch.nn.Module()
            self.lossAV.FC = torch.nn.Linear(128, 2)

        def forward(self, audio, video):
            embedding, _ = self.model(audio, video)
            return self.lossAV.FC(embedding)

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    model = CpuInference().eval()
    saved = torch.load(weights, map_location="cpu", weights_only=True)
    model.load_state_dict({key: value for key, value in saved.items() if not key.startswith("lossV.")}, strict=True)
    return model


def score(args):
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    import cv2
    import numpy as np
    import torch

    if digest(args.prior_probe) != ASD_PROBE_SHA:
        raise ValueError("Expected the pinned prior LR-ASD audit probe")
    pinned = runpy.run_path(str(args.prior_probe))
    model = load_lr(args, pinned, torch)
    from python_speech_features import mfcc

    fixtures = read(args.fixtures)
    associated = read(args.tracks)
    if associated["fixtures_sha256"] != digest(args.fixtures):
        raise ValueError("Track data are for another fixture generation")
    ready = {}
    for key, clip in representatives(fixtures).items():
        ready[key] = crop_tracks(
            cv2, np, pinned, args.ffmpeg, asset_for(args, clip), associated["pictures"][key],
        )
    outcomes = {}
    for key, clip in fixtures["clips"].items():
        started = time.perf_counter()
        asset = asset_for(args, clip)
        samples = pinned["ff_decode"](args.ffmpeg, asset, "-map", "0:a:0", "-vn",
                                      "-ac", "1", "-ar", str(RATE), "-f", "s16le")
        if hashlib.sha256(samples).hexdigest() != clip["pcm_sha256"]:
            raise ValueError(f"{key}: the PCM clock or bytes changed")
        audio = np.frombuffer(samples, dtype="<i2")
        features = mfcc(audio, RATE, numcep=13, winlen=.025, winstep=.01)
        logits = [pinned["infer"](np, torch, model, face, features) for face in ready[clip["picture_key"]]]
        windows = min(map(len, logits)) // WINDOW
        rows = []
        info = associated["pictures"][clip["picture_key"]]
        for index in range(windows):
            start = index * WINDOW
            averages = [float(np.mean(side[start:start + WINDOW])) for side in logits]
            positives = [side for side, value in enumerate(averages) if value >= 0]
            raw = positives[0] if len(positives) == 1 else None
            enough_faces = window_geometry(info, start)
            pulse = audio[start * RATE // FPS:(start + WINDOW) * RATE // FPS]
            non_silent = np.any(pulse)
            rows.append({
                "frame": start, "active_source_passages": annotation(clip, start),
                "fresh_pair": enough_faces, "mean_logits": [round(value, 3) for value in averages],
                "raw_close": raw, "gated_close": raw if enough_faces and non_silent else None,
            })
        outcomes[key] = {
            "asset_sha256": clip["sha256"], "raw": tally(rows, "raw_close"), "guarded": tally(rows, "gated_close"),
            "frames_scored": windows * WINDOW, "elapsed_s": round(time.perf_counter() - started, 3), "windows": rows,
        }
        print(key, outcomes[key]["guarded"], flush=True)
    write(args.output, {"fixture_sha256": digest(args.fixtures), "tracks_sha256": digest(args.tracks),
                        "prior_probe_sha256": ASD_PROBE_SHA, "torch": torch.__version__, "outcomes": outcomes})


def compare_motion(args):
    import numpy as np

    if digest(args.openshorts) != OPENSHORTS_SHA:
        raise ValueError("Expected the pinned OpenShorts active_speaker.py")
    os.environ["PATH"] = str(args.ffmpeg.resolve().parent) + os.pathsep + os.environ.get("PATH", "")
    upstream = runpy.run_path(str(args.openshorts))
    fixtures = read(args.fixtures)
    tracking = read(args.tracks)
    paired_score = read(args.score)
    if tracking["fixtures_sha256"] != digest(args.fixtures) or paired_score["tracks_sha256"] != digest(args.tracks):
        raise ValueError("Compare the same fixture and tracking generation")
    rows_by_clip = {}
    for key, clip in fixtures["clips"].items():
        boxes = []
        for side in (0, 1):
            current = [row["selected"][side] for row in tracking["pictures"][clip["picture_key"]]]
            boxes.append([int(value) for value in np.median([item["box"] for item in current if item], axis=0)])
        asset = str(asset_for(args, clip).resolve())
        duration = fixtures["frames"] / FPS
        mouth_activity = upstream["decode_activity"](asset, 0, duration, boxes, FPS)
        audio_level = upstream["audio_envelope"](asset, 0, duration)
        votes = upstream["attribute_windows"](upstream["normalise_activity"](mouth_activity), audio_level)
        rows = paired_score["outcomes"][key]["windows"]
        if len(votes) < len(rows) or len(audio_level) < len(rows):
            raise ValueError("OpenShorts does not cover the paired clock")
        alignment = [
            {"frame": row["frame"], "active_source_passages": row["active_source_passages"], "motion_close": vote}
            for row, vote in zip(rows, votes[:len(rows)], strict=True)
        ]
        rows_by_clip[key] = {"fixed_boxes": boxes, "tally": tally(alignment, "motion_close"), "windows": alignment}
    write(args.output, {"upstream_sha256": OPENSHORTS_SHA, "fixture_sha256": digest(args.fixtures),
                        "paired_score_sha256": digest(args.score), "outcomes": rows_by_clip})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    phases = parser.add_subparsers(dest="phase", required=True)
    for function, inputs in (
        (detect, ("model",)), (track, ("detections",)), (score, ("tracks", "prior-probe", "source", "mfcc", "ffmpeg")),
        (compare_motion, ("tracks", "score", "openshorts", "ffmpeg")),
    ):
        phase = phases.add_parser(function.__name__)
        for field in ("fixtures", "output", *inputs):
            phase.add_argument(f"--{field}", type=Path, required=True)
        phase.set_defaults(run=function)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
