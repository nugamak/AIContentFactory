"""Exercise the pinned, dependency-free FramePack bucket module on Windows."""
import hashlib
import json
from pathlib import Path
import platform
import runpy
import sys
import time

source = Path(sys.argv[1])
bucket = runpy.run_path(source)["find_nearest_bucket"]
sizes = [(1080, 1920), (1920, 1080), (640, 640), (1, 1), (0, 0), (135, 240)]
output = [bucket(*size) for size in sizes]
assert output == [(480, 832), (832, 480), (640, 608), (640, 608), (960, 416), (480, 832)], output
try:
    bucket(1080, 1920, resolution=720)
except KeyError as err:
    bad_resolution = str(err)
else:
    raise AssertionError("unsupported resolution should be rejected")
start = time.perf_counter()
for _ in range(1000):
    bucket(1080, 1920)
elapsed = (time.perf_counter() - start) * 1000
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "canonicalOrder": ["height", "width"], "cases": list(zip(sizes, output)),
    "unsupported720Error": bad_resolution, "calls": 1000, "elapsedMs": round(elapsed, 3),
    "checkpointLoaded": False, "uiStarted": False,
}, indent=2))
