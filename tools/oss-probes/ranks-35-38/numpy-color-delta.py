"""Compare exact and tolerance-based pixel checks with signed NumPy deltas."""
import json
import platform
from statistics import median
from time import perf_counter

import numpy as np

h, w = 360, 640
rgb = np.zeros((h, w, 3), dtype=np.uint8)
output = rgb.copy()
output[100:120, 250:290, 0] = 255
output[30, 70] = 2
threshold = 8


def compare_python():
    before, after = rgb.tobytes(), output.tobytes()
    return sum(1 for i in range(0, len(before), 3)
               if any(abs(before[i + c] - after[i + c]) > threshold for c in range(3)))


def compare_numpy():
    delta = np.abs(np.subtract(rgb, output, dtype=np.int16))
    return np.count_nonzero(np.any(delta > threshold, axis=2))


def timed(function):
    times = []
    for _ in range(7):
        start = perf_counter()
        assert function() == 800
        times.append((perf_counter() - start) * 1000)
    return median(times)


# An unsigned subtraction can hide a full-range error in the opposite direction.
assert np.subtract(np.uint8(0), np.uint8(255)) == 1
delta = np.abs(np.subtract(rgb, output, dtype=np.int16))
changed = delta.max(axis=2) > threshold
rows, columns = changed.nonzero()
bounds = [int(columns.min()), int(rows.min()), int(columns.max()) + 1, int(rows.max()) + 1]
assert bounds == [250, 100, 290, 120]
outside = changed.copy()
outside[100:120, 250:290] = False
assert not outside.any()
assert np.count_nonzero(np.any(rgb != output, axis=2)) == 801
print(json.dumps({
    "platform": platform.system(), "numpy": np.__version__, "shape": [h, w, 3],
    "exact_changed_pixels": 801, "above_tolerance_pixels": int(changed.sum()),
    "outside_tolerance_pixels": int(outside.sum()), "bounds_xyxy_half_open": bounds, "tolerance": threshold,
    "python_median_ms": round(timed(compare_python), 3),
    "numpy_median_ms": round(timed(compare_numpy), 3),
}, indent=2))
