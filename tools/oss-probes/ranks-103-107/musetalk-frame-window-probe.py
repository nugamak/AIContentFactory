"""Exercise the pinned timing method with deterministic Whisper-shaped tensors."""
import ast
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
from types import SimpleNamespace

import torch
from einops import rearrange

source = Path(sys.argv[1]).read_bytes()
tree = ast.parse(source)
node = next(x for x in ast.walk(tree) if isinstance(x, ast.FunctionDef) and x.name == "get_whisper_chunk")
namespace = {"torch":torch, "math":math, "rearrange":rearrange}
exec(compile(ast.Module(body=[node],type_ignores=[]), "<pinned-MuseTalk>", "exec"), namespace)

class FixedFeatureEncoder:
    """No checkpoint, only a known 150×8 output."""
    def encoder(self, _input, output_hidden_states):
        assert output_hidden_states
        feature = torch.arange(150, dtype=torch.float32).reshape(1,150,1).repeat(1,1,8)
        return SimpleNamespace(hidden_states=(feature, feature+1000))

chunk = namespace["get_whisper_chunk"]
fps = (24, 24_000 / 1001, 25, 30, 30_000 / 1001)
rows = []
for rate in fps:
    output = chunk(None,[torch.zeros((1,1))], 'cpu', torch.float32, FixedFeatureEncoder(), 32_000,rate)
    rows.append({"fps":rate, "upstreamFrames":output.shape[0],"floorAtProvidedRate":math.floor(2*rate),
                 "firstWindowShape":list(output[0].shape)})
assert [r["upstreamFrames"] for r in rows] == [48,46,50,60,58]
assert [r["floorAtProvidedRate"] for r in rows] == [48,47,50,60,59]
print(json.dumps({
    "platform":platform.system(),"torch":torch.__version__,"sourceSha256":hashlib.sha256(source).hexdigest(),
    "durationSeconds":2,"comparison":rows,"syntheticHiddenStates":True,"modelLoaded":False,
},indent=2))
