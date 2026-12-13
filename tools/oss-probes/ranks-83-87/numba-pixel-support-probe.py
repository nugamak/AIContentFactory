"""Compare exact changed-pixel support after masking in NumPy and Numba."""
import json
import platform
from statistics import median
import time

import llvmlite
import numba
import numpy as np


@numba.njit(cache=False)
def compiled_support(a, b, region, minimum):
    count = 0
    for y in range(a.shape[0]):
        for x in range(a.shape[1]):
            if region[y, x]:
                d = np.int16(a[y, x]) - np.int16(b[y, x])
                if abs(d) > minimum:
                    count += 1
    return count


def numpy_support(a, b, region, minimum):
    d = a.astype(np.int16) - b.astype(np.int16)
    return int(np.count_nonzero(region & (np.abs(d) > minimum)))


def elapsed(call, *args):
    start = time.perf_counter_ns()
    result = call(*args)
    return result, (time.perf_counter_ns() - start) / 1e6


a = np.zeros((720, 1280), dtype=np.uint8)
b = a.copy()
a[100:120, 10:60] = 170
b[400:420, 10:60] = 170
b[425:445, 10:60] = 3
b[500:510, 1000:1100] = 255
region = np.zeros_like(a, dtype=bool)
region[50:600, :640] = True
args = (a, b, region, 3)
result, cold_ms = elapsed(compiled_support, *args)
assert result == numpy_support(*args) == 2000
hot = [elapsed(compiled_support, *args)[1] for _ in range(15)]
array = [elapsed(numpy_support, *args)[1] for _ in range(15)]
assert len(compiled_support.nopython_signatures) == 1
print(json.dumps({
    "platform": platform.system(), "numba": numba.__version__,
    "llvmlite": llvmlite.__version__, "numpy": np.__version__, "shape": a.shape,
    "signedThresholdExclusive": 3, "maskedPixelsAboveThreshold": result,
    "jitFirstCallMs": round(cold_ms, 3), "jitHotMedianMs": round(median(hot), 3),
    "numpyMedianMs": round(median(array), 3), "samplesPerMedian": len(hot), "diskCacheEnabled": False,
}, indent=2))
