"""Level and crop an original portrait using five authored points and pinned LivePortrait geometry."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import cv2
import numpy as np


SOURCE_BLOBS = {
    "crop.py": "fd8b8a47fda1d8ae8909ff24558c96d04cdfde16",
    "rprint.py": "c43a42f9855bbb019725e6c2b6c6c50e6fa4d0c5",
}


def load_geometry(source):
    with tempfile.TemporaryDirectory() as temp:
        package = Path(temp) / "_factory_liveportrait_geometry"
        package.mkdir()
        (package / "__init__.py").touch()
        for name, expected in SOURCE_BLOBS.items():
            raw = (source / name).read_bytes()
            if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != expected:
                raise ValueError(f"{name} differs from the pinned LivePortrait revision")
            (package / name).write_bytes(raw)
        sys.path.insert(0, temp)
        try:
            from _factory_liveportrait_geometry.crop import crop_image
        finally:
            sys.path.remove(temp)
    return crop_image


def prepare(image_path, annotations, output, geometry, scale):
    if output.exists():
        raise FileExistsError(output)
    raw = image_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if annotations.get("image_sha256") != digest:
        raise ValueError("The points belong to a different source image")
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        raise ValueError("Could not decode the source image")
    height, width = image.shape[:2]
    points = np.asarray(annotations["points"], dtype=np.float32)
    if (points.shape != (5, 2) or not np.isfinite(points).all()
            or (points < 0).any() or (points >= [width, height]).any()):
        raise ValueError("Expected five finite pixel positions inside the image")
    eye_axis = points[1] - points[0]
    mouth_axis = points[4] - points[3]
    down = (points[3] + points[4] - points[0] - points[1]) / 2
    cross = eye_axis[0] * down[1] - eye_axis[1] * down[0]
    if (np.linalg.norm(eye_axis) < 2 or np.linalg.norm(down) < 2
            or np.dot(eye_axis, mouth_axis) <= 0 or cross <= np.linalg.norm(eye_axis)):
        raise ValueError("Degenerate or incorrectly ordered eye and mouth landmarks")
    if not 1 <= scale <= 8:
        raise ValueError("Crop scale must be between 1 and 8")
    result = geometry(image, points, dsize=256, scale=scale, vy_ratio=-0.1, flag_do_rot=True)
    encoded, png = cv2.imencode(".png", result["img_crop"])
    if not encoded:
        raise ValueError("Could not encode the portrait crop")
    receipt = {
        "image_sha256": digest, "source_size": [width, height], "points": points.tolist(),
        "scale": scale, "crop_size": 256, "crop_sha256": hashlib.sha256(png).hexdigest(),
        "source_to_crop": result["M_o2c"].tolist(), "crop_to_source": result["M_c2o"].tolist(),
        "crop_points": result["pt_crop"].tolist(), "opencv": cv2.__version__,
        "upstream_crop_git_blob": SOURCE_BLOBS["crop.py"],
    }
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "crop"
        stage.mkdir()
        (stage / "portrait.png").write_bytes(png.tobytes())
        (stage / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        stage.rename(output)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing the pinned crop.py and rprint.py")
    parser.add_argument("image", type=Path)
    parser.add_argument("annotations", type=Path, help="JSON with image_sha256 and five points in stored pixel coordinates")
    parser.add_argument("output", type=Path, help="new directory for the PNG and transform receipt")
    parser.add_argument("--scale", type=float, default=3.0, help="crop side as a multiple of the sparse landmark extent")
    args = parser.parse_args()
    prepare(args.image, json.loads(args.annotations.read_bytes()), args.output, load_geometry(args.source), args.scale)
