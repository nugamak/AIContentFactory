"""Qualify MediaPipe VIDEO detections and a conservative two-face gate on local fixtures."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import time


MODEL_SHA256 = "3698b18f063835bc609069ef052228fbe86d9c9a6dc8dcb7c7c2d69aed2b181b"
CASCADE_SHA256 = "0f7d4527844eb514d4a4948e822da90fbb16a34a0bbbbc6adc6498747a5aafb0"
FPS = 30
SAMPLE_STRIDE = 6
MATCH_IOU = 0.35
CONTINUITY_IOU = 0.30
MIN_SIZE = 24
DETECTION_CONFIDENCE = 0.50


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def iou(first, second):
    ax, ay, aw, ah = first
    bx, by, bw, bh = second
    width = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    height = max(0, min(ay + ah, by + bh) - max(ay, by))
    intersection = width * height
    return intersection / (aw * ah + bw * bh - intersection)


def match_boxes(detected, expected):
    options = [
        {index for index, box in enumerate(detected) if iou(box, face) >= MATCH_IOU}
        for face in expected
    ]
    return {
        "matches": sum(map(bool, options)),
        "distinct_pair": len(options) == 2 and any(a != b for a in options[0] for b in options[1]),
        "extras": len(set(range(len(detected))).difference(*options)),
    }


def gate(boxes, previous, width, height):
    """Assess geometry and consecutive overlap before an attribution model could run."""
    if len(boxes) != 2:
        return "missing_pair" if len(boxes) < 2 else "extra_face", []
    ordered = sorted(boxes)
    if any(w < MIN_SIZE or h < MIN_SIZE or min(x, y) <= 0 or x + w >= width or y + h >= height
           for x, y, w, h in ordered):
        return "partial_face", []
    if ordered[0][0] + ordered[0][2] >= ordered[1][0]:
        return "overlap", []
    if not previous:
        return "start_pair", ordered
    if any(iou(old, new) < CONTINUITY_IOU for old, new in zip(previous, ordered, strict=True)):
        return "discontinuous", ordered
    return "continuous_pair", ordered


def make_detector(mp, model):
    options = mp.tasks.vision.FaceDetectorOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path=str(model),
            delegate=mp.tasks.BaseOptions.Delegate.CPU,
        ),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        min_detection_confidence=DETECTION_CONFIDENCE,
    )
    return mp.tasks.vision.FaceDetector.create_from_options(options)


def detect(mp, cv, detector, frame, frame_index):
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv.cvtColor(frame, cv.COLOR_BGR2RGB))
    result = detector.detect_for_video(image, round(frame_index * 1000 / FPS))
    rows = []
    for detection in result.detections:
        box = detection.bounding_box
        rows.append({
            "box": [box.origin_x, box.origin_y, box.width, box.height],
            "confidence": round(detection.categories[0].score, 4),
        })
    return rows


def run_clip(mp, cv, model, cascade, input_path, expected_sha):
    if digest(input_path) != expected_sha:
        raise ValueError(f"{input_path.name} does not match the recorded bytes")
    capture = cv.VideoCapture(str(input_path))
    if not capture.isOpened():
        raise ValueError(f"Unable to read {input_path.name}")
    rows = {}
    timings = []
    cascade_timings = []
    previous = []
    try:
        if abs(capture.get(cv.CAP_PROP_FPS) - FPS) > .01:
            raise ValueError("This benchmark requires 30 fps excerpts")
        nframes = int(capture.get(cv.CAP_PROP_FRAME_COUNT))
        with make_detector(mp, model) as detector:
            for frame_index in range(nframes):
                if not capture.grab():
                    raise ValueError(f"Decoder stopped at frame {frame_index}")
                if frame_index % SAMPLE_STRIDE:
                    continue
                ok, frame = capture.retrieve()
                if not ok:
                    raise ValueError(f"Decoder could not retrieve frame {frame_index}")
                start = time.perf_counter()
                detections = detect(mp, cv, detector, frame, frame_index)
                timings.append(time.perf_counter() - start)
                start = time.perf_counter()
                old_boxes = cascade.detectMultiScale(
                    cv.cvtColor(frame, cv.COLOR_BGR2GRAY), scaleFactor=1.1, minNeighbors=4, minSize=(24, 24),
                )
                cascade_timings.append(time.perf_counter() - start)
                height, width = frame.shape[:2]
                state, previous = gate([row["box"] for row in detections], previous, width, height)
                rows[frame_index] = {
                    "detections": detections, "cascade_boxes": [list(map(int, box)) for box in old_boxes], "state": state,
                }
    finally:
        capture.release()
    return rows, {
        "frames_source": nframes,
        "sample_count": len(rows),
        "states": dict(Counter(row["state"] for row in rows.values())),
        "median_detector_ms": round(statistics.median(timings) * 1000, 3),
        "median_cascade_ms": round(statistics.median(cascade_timings) * 1000, 3),
    }


def evaluate(cases, baseline, assets_root, model, cascade, mp, cv):
    receipts = {}
    for case, fixture in cases.items():
        rows, summary = run_clip(mp, cv, model, cascade, assets_root / fixture["file"], fixture["sha256"])
        observations = []
        for frame, expected in fixture.get("annotated_frames", {}).items():
            row = rows[int(frame)]
            score = match_boxes([d["box"] for d in row["detections"]], expected)
            control = match_boxes(row["cascade_boxes"], expected)
            observations.append({
                "frame": int(frame), "expected_faces": len(expected), "blazeface": score, "cascade": control,
                "state": row["state"],
            })
        old_scoring = []
        prior = baseline.get(fixture.get("baseline"))
        if prior:
            if fixture["sha256"] != prior["sha256"]:
                raise ValueError("Fixed-box comparison requires the exact earlier excerpt")
            previous_boxes = prior["boxes"]
            for index, active in prior["label_windows"].items():
                frame = int(index) * 12 + 6
                boxes = [d["box"] for d in rows[frame]["detections"]]
                old_scoring.append({
                    "frame": frame,
                    "blazeface_active": bool(match_boxes(boxes, [previous_boxes[active]])["matches"]),
                    "blazeface_pair": match_boxes(boxes, previous_boxes)["distinct_pair"],
                    "cascade_active": bool(match_boxes(rows[frame]["cascade_boxes"], [previous_boxes[active]])["matches"]),
                    "cascade_pair": match_boxes(rows[frame]["cascade_boxes"], previous_boxes)["distinct_pair"],
                })
        receipts[case] = {
            "input_sha256": fixture["sha256"], **summary,
            "prior_fixed_box_comparison": old_scoring,
            "annotated_frames": observations,
            "samples": rows,
        }
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "cascade", "baseline", "reference", "assets", "output"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args()
    if digest(args.model) != MODEL_SHA256:
        raise ValueError("Unexpected BlazeFace Full Range model bytes")
    if digest(args.cascade) != CASCADE_SHA256:
        raise ValueError("Unexpected OpenCV frontal cascade bytes")

    import cv2
    import mediapipe as mp

    cv2.setNumThreads(2)
    cascade = cv2.CascadeClassifier(str(args.cascade))
    if cascade.empty():
        raise ValueError("Could not load the OpenCV cascade")
    fixture = json.loads(args.reference.read_bytes())
    baseline = json.loads(args.baseline.read_bytes())
    report = {
        "model_sha256": MODEL_SHA256,
        "cascade_sha256": CASCADE_SHA256,
        "baseline_sha256": digest(args.baseline),
        "reference_sha256": digest(args.reference),
        "mediapipe": mp.__version__,
        "opencv": cv2.__version__,
        "sample_stride": SAMPLE_STRIDE,
        "confidence": DETECTION_CONFIDENCE,
        "match_iou": MATCH_IOU,
        "continuity_iou": CONTINUITY_IOU,
        "cases": evaluate(fixture["sources"], baseline["sources"], args.assets, args.model, cascade, mp, cv2),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
