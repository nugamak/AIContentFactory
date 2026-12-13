"""Exercise the upstream Apache-2.0 tensor helper without importing SAM2."""
import ast
import hashlib
import json
from pathlib import Path
import platform
import sys
import time

import torch

source = Path(sys.argv[1]).read_bytes()
sha256 = hashlib.sha256(source).hexdigest()
tree = ast.parse(source)
node = next(item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == "mask_to_box")
scope = {"torch": torch}
exec(compile(ast.Module(body=[node], type_ignores=[]), "<pinned-SAM2-misc>", "exec"), scope)
mask_to_box = scope["mask_to_box"]

masks = torch.zeros((4, 1, 5, 7), dtype=torch.bool, device="cpu")
masks[0, 0, 1:4, 2:6] = True
masks[1, 0, 0, 6] = True
masks[2, 0, 0, 0] = masks[2, 0, 4, 6] = True
boxes = mask_to_box(masks)
expected = [[[2, 1, 5, 3]], [[6, 0, 6, 0]], [[0, 0, 6, 4]], [[7, 5, -1, -1]]]
assert list(boxes.shape) == [4, 1, 4]
assert boxes.tolist() == expected
assert torch.count_nonzero(masks).item() == 15
try:
    mask_to_box(masks.to(torch.float32))
except RuntimeError as err:
    float_dtype_failure = str(err)
else:
    raise AssertionError("float condition should be rejected")

torch.set_num_threads(1)
mask_to_box(masks)
started = time.perf_counter()
for _ in range(100):
    mask_to_box(masks)
elapsed_ms = (time.perf_counter() - started) * 1000
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "torch": torch.__version__, "device": str(masks.device), "sourceSha256": sha256,
    "inputShape": list(masks.shape), "output": boxes.tolist(),
    "floatDtypeError": float_dtype_failure, "calls": 100, "elapsedMs": round(elapsed_ms, 3),
    "checkpointLoaded": False, "extensionStarted": False,
}, indent=2))
