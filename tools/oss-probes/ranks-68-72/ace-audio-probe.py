"""Compare exact ACE-Step audio leaves on authored stereo arrays."""
import ast
import hashlib
import json
from pathlib import Path
import platform
import sys
from typing import Union

import numpy as np
import torch

source = Path(sys.argv[1]).read_bytes()
names = {"apply_fade", "normalize_audio"}
module = ast.parse(source)
nodes = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name in names]
assert {node.name for node in nodes} == names
scope = {"np": np, "torch": torch, "Union": Union}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "<pinned-ACE-Step-utils>", "exec"), scope)
fade, normalize = scope["apply_fade"], scope["normalize_audio"]

samples = np.repeat(np.array([[.25], [.5]], dtype=np.float32), 5, axis=1)
both = fade(samples, 3, 3)
tensor = fade(torch.tensor(samples), 3, 3).numpy()
assert np.array_equal(both, tensor)
assert np.array_equal(samples, np.repeat(np.array([[.25], [.5]], dtype=np.float32), 5, axis=1))
assert tuple(both.shape) == (2, 5)
single = fade(samples, 1, 1)
assert single[1, 0] == 0 and single[1, -1] == .5
peak = normalize(samples, -1)
assert abs(float(np.max(peak)) - 10 ** (-1 / 20)) < 1e-6
assert float(peak[0, 0] / peak[1, 0]) == .5
silent = np.zeros_like(samples)
assert normalize(silent) is silent
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "numpy": np.__version__, "torch": torch.__version__,
    "sourceSha256": hashlib.sha256(source).hexdigest(),
    "stereoFade": both.tolist(), "sameTensorAndArray": bool(np.array_equal(both, tensor)),
    "singleSampleFadeInFirst": float(single[1, 0]), "singleSampleFadeOutLast": float(single[1, -1]),
    "normalizedPeak": float(np.max(peak)), "peakPreservesMixRatio": .5,
    "silentOutputAliasesInput": True, "modelsLoaded": False,
}, indent=2))
