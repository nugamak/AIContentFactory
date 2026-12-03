"""Verify the five-point portrait crop on an authored asymmetric drawing and known transforms."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pose-motion"))
from portrait_crop import load_geometry, prepare


def verify(source):
    crop = load_geometry(source)
    points = np.float32([[148, 168], [210, 168], [182, 191], [160, 216], [201, 216]])
    head = np.float32([[180, 95], [251, 181], [180, 251], [109, 181]])
    colors = [(242, 90, 60), (45, 80, 238), (64, 235, 117), (245, 220, 60), (181, 50, 177)]
    base = np.full((360, 360, 3), (33, 39, 49), dtype=np.uint8)
    cv2.ellipse(base, (180, 175), (71, 80), 0, 0, 360, (152, 187, 217), -1)
    for point, color in zip(points.astype(int), colors):
        cv2.circle(base, tuple(point), 7, color, -1)
    results = []
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for i, (angle, zoom, dx, dy) in enumerate(((0, 1, 0, 0), (24, 1, -24, 8),
                                                   (-33, 0.8, 24, -16), (12, 1.15, 15, 6))):
            matrix = cv2.getRotationMatrix2D((180, 180), angle, zoom)
            matrix[:, 2] += [dx, dy]
            image = cv2.warpAffine(base, matrix, (360, 360))
            image_path = work / f"case-{i}.png"
            if not cv2.imwrite(str(image_path), image):
                raise ValueError("Could not write control image")
            authored = points @ matrix[:, :2].T + matrix[:, 2]
            annotation = {"image_sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                          "points": authored.tolist()}
            directory = work / f"output-{i}"
            receipt = prepare(image_path, annotation, directory, crop, 3.5)
            png = cv2.imread(str(directory / "portrait.png"))
            mapped = np.array(receipt["crop_points"])
            inverted = np.array(receipt["crop_to_source"])
            error = np.max(np.abs(mapped @ inverted[:2, :2].T + inverted[:2, 2] - authored))
            residual = abs(mapped[0, 1] - mapped[1, 1])
            if error >= 0.001 or residual >= 3:
                raise ValueError("Landmark round trip or roll correction failed")
            for (x, y), color in zip(np.rint(mapped).astype(int), colors):
                if not np.array_equal(png[y, x], color):
                    raise ValueError("A colored landmark lost its source pixel identity")
            forward = np.array(receipt["source_to_crop"])
            outline = (head @ matrix[:, :2].T + matrix[:, 2]) @ forward[:2, :2].T + forward[:2, 2]
            if np.min(outline) < 0 or np.max(outline) >= 256:
                raise ValueError("Crop clipped an authored head extremity")
            compressed = (directory / "portrait.png").read_bytes()
            if hashlib.sha256(compressed).hexdigest() != receipt["crop_sha256"]:
                raise ValueError("Crop receipt digest mismatch")
            results.append({"roll_degrees": angle, "zoom": zoom, "offset_px": [dx, dy],
                            "max_inverse_error_px": float(error), "eye_height_difference_px": float(residual),
                            "all_five_landmark_colors_preserved": True, "head_extremities_inside": True,
                            "decoded_bgr_sha256": hashlib.sha256(png).hexdigest()})
        failures = [
            {"image_sha256": "0"*64, "points": authored.tolist()},
            {**annotation, "points": [[18, 18]]*5},
            {**annotation, "points": authored[[1, 0, 2, 3, 4]].tolist()},
            {**annotation, "points": [[-1, 0], *authored[1:].tolist()]},
        ]
        for annotations in failures:
            dest = work / "invalid"
            try:
                prepare(image_path, annotations, dest, crop, 3.5)
            except ValueError:
                if dest.exists():
                    raise ValueError("An invalid input produced an output")
            else:
                raise ValueError("An invalid input passed")
    return {"opencv": cv2.__version__, "controls": results, "rejected_inputs": len(failures)}


def beacon(source, destination):
    fixtures = Path(__file__).resolve().parents[1] / "pose-motion" / "fixtures"
    sys.path.insert(0, str(fixtures))
    from render_beacon import FIXED_ORDER, body, compose

    poses = json.loads((fixtures / "beacon-poses.json").read_bytes())
    frame = compose(body(), poses["authoring"]["shoulder_elbow_hand"]["rest"], FIXED_ORDER, mouth_height=7)
    with tempfile.TemporaryDirectory() as temp:
        image = Path(temp) / "beacon.png"
        frame.save(image)
        annotations = {"image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                       "points": [[133, 109], [178, 109], [156, 119], [145, 131], [167, 131]]}
        return prepare(image, annotations, destination, load_geometry(source), 3.4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--beacon", type=Path, help="also export the original Beacon front pose to a new directory")
    args = parser.parse_args()
    report = verify(args.source)
    if args.beacon:
        report["beacon"] = beacon(args.source, args.beacon)
    print(json.dumps(report, indent=2))
