"""Exercise only face_align.py with synthetic geometry and a synthetic RGB plate."""
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys

import cv2
import numpy as np
import skimage

source = Path(sys.argv[1])
digest = hashlib.sha256(source.read_bytes()).hexdigest()
assert digest == "a8b34ddd06716f5ca7e7501415cbd3789ccbce18db9e557b35e537695290d922"
spec = importlib.util.spec_from_file_location("pinned_face_align", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
target = module.arcface_dst.astype(np.float64)
angle = np.deg2rad(22.5)
r = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
source_points = (target @ r.T) * 1.25 + [40.0, 10.0]

rgb = np.zeros((216, 240, 3), dtype=np.uint8)
for x, y in source_points:
    cv2.circle(rgb, (round(x), round(y)), 3, (20, 90, 150), -1)
warp, matrix = module.norm_crop2(rgb, source_points, image_size=112)
assert warp.shape == (112, 112, 3) and np.count_nonzero(warp) > 0
projected = np.column_stack((source_points, np.ones(5))) @ matrix.T
error = float(np.max(np.linalg.norm(projected - target, axis=1)))
assert error < 1e-5
with np.errstate(invalid="ignore", divide="ignore"):
    degenerate = module.estimate_norm(np.tile([2.0, 2.0], (5, 1)))
print(json.dumps({
    "platform": platform.system(),
    "source_sha256": digest,
    "opencv": cv2.__version__, "numpy": np.__version__, "scikit_image": skimage.__version__,
    "max_landmark_residual_px": error, "crop_shape": list(warp.shape),
    "coincident_points_return_finite_matrix": bool(np.isfinite(degenerate).all()),
    "model_used": False,
}, indent=2))
