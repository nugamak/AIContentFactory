"""Exercise two pinned NeMo VAD postprocessing functions on CPU intervals."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys
import time

import torch

source = Path(sys.argv[1]).read_bytes()
tree = ast.parse(source)
names = {"merge_overlap_segment", "filter_short_segments"}
nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
assert {node.name for node in nodes} == names
# TorchScript reads source from disk, including the upstream JIT decorator.
scratch = Path(__file__).with_name("selected_nemo_functions.py")
scratch.write_text("import torch\n\n" + ast.unparse(ast.Module(body=nodes, type_ignores=[])) + "\n", encoding="utf-8")
spec = importlib.util.spec_from_file_location("selected_nemo_functions", scratch)
component = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = component
spec.loader.exec_module(component)
merge = component.merge_overlap_segment
filter_short = component.filter_short_segments

torch.set_num_threads(1)
touching = torch.tensor([[2.0, 3.0], [0.0, 2.0], [4.0, 5.0]], dtype=torch.float64)
nested = torch.tensor([[0.0, 4.0], [1.0, 2.0], [3.0, 5.0]], dtype=torch.float64)
boundary = torch.tensor([[0.0, 0.125], [1.0, 1.25], [2.0, 2.5]], dtype=torch.float64)
touch_out = merge(touching).tolist()
nested_out = merge(nested).tolist()
threshold_out = filter_short(boundary, .25).tolist()
assert touch_out == [[0.0, 3.0], [4.0, 5.0]]
assert nested_out == [[0.0, 2.0], [3.0, 5.0]]
assert threshold_out == [[1.0, 1.25], [2.0, 2.5]]
start = time.perf_counter()
for _ in range(100):
    merge(nested)
elapsed = (time.perf_counter() - start) * 1000
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "torch": torch.__version__, "sourceSha256": hashlib.sha256(source).hexdigest(),
    "device": "cpu", "testClock": "synthetic seconds",
    "touchingOutput": touch_out, "nestedOutput": nested_out,
    "nestedExpectedUnion": [[0.0, 5.0]], "thresholdSeconds": .25, "thresholdOutput": threshold_out,
    "calls": 100, "elapsedMs": round(elapsed, 3), "modelsLoaded": False,
}, indent=2))
