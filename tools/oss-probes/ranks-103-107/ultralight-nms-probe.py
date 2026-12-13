"""Run Ultra-Light's exact NumPy NMS helper on anonymous rectangles."""
import hashlib
import json
from pathlib import Path
import platform
import runpy
import sys

import numpy as np

source = Path(sys.argv[1])
nms = runpy.run_path(source)["hard_nms"]
boxes = np.array([[0,0,10,10,.95], [1,1,11,11,.93], [20,20,30,30,.7]])
kept = nms(boxes, .5)
high_only = nms(boxes, .5, candidate_size=1)
empty = nms(np.empty((0,5)), .5)
assert kept.tolist() == [boxes[0].tolist(), boxes[2].tolist()]
assert high_only.tolist() == [boxes[0].tolist()]
assert empty.shape == (0,5)
print(json.dumps({
    "platform": platform.system(), "numpy": np.__version__,
    "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "iouThreshold": .5, "retained": kept.tolist(), "candidateSizeOne": high_only.tolist(),
    "emptyShape": empty.shape, "detectionModelStarted": False,
}, indent=2))
