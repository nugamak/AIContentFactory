"""Evaluate only DiffSynth's pinned CPU safetensors loader."""
import ast
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile

import safetensors
from safetensors.torch import save_file
import torch

source = Path(sys.argv[1]).read_bytes()
tree = ast.parse(source)
node = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "SafetensorsLibraryLoader")
scope = {}
exec(compile(ast.Module(body=[node], type_ignores=[]), "<pinned-DiffSynth-loader>", "exec"), scope)
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "контроль слой.safetensors"
    save_file({"layer.one": torch.tensor([1, 2, 3], dtype=torch.float32),
               "layer.two": torch.tensor([[4, 5]], dtype=torch.float32)}, path)
    loader = scope["SafetensorsLibraryLoader"](path, "cpu")
    keys = list(loader.keys())
    assert keys == ["layer.one", "layer.two"]
    edited = loader.get_tensor("layer.one", dtype=torch.float64, device="cpu")
    edited[0] = 900
    readback = loader.get_tensor("layer.one")
    assert readback.tolist() == [1, 2, 3]
    assert edited.dtype == torch.float64 and readback.dtype == torch.float32
    loader.close()
    moved = path.with_name("перенесённый слой.safetensors")
    path.rename(moved)
    moved.unlink()
print(json.dumps({
    "platform": platform.system(), "torch": torch.__version__, "safetensors": safetensors.__version__,
    "sourceSha256": hashlib.sha256(source).hexdigest(),
    "keys": keys, "changedReturnedTensor": edited.tolist(),
    "unchangedReadback": readback.tolist(), "renameAndDeleteWhileTensorsAlive": True,
    "syntheticTensorsOnly": True, "gpuPrefetchStarted": False,
}, indent=2))
