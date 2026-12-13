"""Compare exact pinned RVM guided refinement with bilinear upsampling."""
import hashlib
import json
from pathlib import Path
import platform
import runpy
import sys
import time

import torch
from torch.nn import functional as F

torch.set_num_threads(1)
source = Path(sys.argv[1])
refine = runpy.run_path(source)["FastGuidedFilterRefiner"]()
matte = torch.zeros((1, 1, 32, 64))
matte[..., 31:] = 1
guide = matte.repeat(1,3,1,1)
low_guide = F.avg_pool2d(guide, 4)
low_alpha = F.avg_pool2d(matte, 4)
start = time.perf_counter()
_, refined = refine(guide, low_guide, low_guide, low_alpha, None)
wall_ms = (time.perf_counter() - start) * 1000
bilinear = F.interpolate(low_alpha, matte.shape[-2:], mode="bilinear", align_corners=False)
assert tuple(refined.shape) == (1,1,32,64)
guided_mae = torch.mean(torch.abs(refined - matte)).item()
bilinear_mae = torch.mean(torch.abs(bilinear - matte)).item()
assert guided_mae < bilinear_mae
assert torch.max(refined).item() <= 1.01
# An unrelated constant guide has no high-resolution edge to follow.
flat = torch.full_like(guide, .5)
low_flat = F.avg_pool2d(flat, 4)
_, unrelated = refine(flat, low_flat, low_guide, low_alpha, None)
unrelated_mae = torch.mean(torch.abs(unrelated - matte)).item()
assert unrelated_mae > guided_mae
print(json.dumps({
    "platform": platform.system(), "torch": torch.__version__,
    "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "frames": 1, "size": [32,64], "guidedMAE": guided_mae, "bilinearMAE": bilinear_mae,
    "flatGuideMAE": unrelated_mae, "refinementMs": round(wall_ms,3),
    "checkpointLoaded": False, "recurrentMattingStarted": False,
}, indent=2))
