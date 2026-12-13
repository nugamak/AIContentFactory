import argparse
import ast
import contextlib
import hashlib
import io
import json
from pathlib import Path
import platform
import sys

import numpy as np
from PIL import Image
import torch


def save(root, name, files, observations):
    observations.update(platform=platform.platform(), python=platform.python_version())
    observations["sources"] = {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in files}
    (root / f"{name}-result.json").write_text(json.dumps(observations, indent=2), encoding="utf-8")
    print(name, json.dumps(observations))


def cutie(root):
    sys.path.insert(0, str(root))
    from cutie.inference.object_manager import ObjectManager
    manager = ObjectManager()
    initial, _ = manager.add_new_objects([7, 42])
    before = manager.tmp_to_obj_cls(torch.tensor([[0,1,2,9]])).tolist()
    manager.delete_objects(7)
    after = manager.tmp_to_obj_cls(torch.tensor([[0,1,2,9]])).tolist()
    new_tmp = manager.find_tmp_by_id(42)
    assert initial == [1,2] and before == [[0,7,42,0]]
    assert after == [[0,42,0,0]] and new_tmp == 1
    save(root, "cutie", [
        "cutie/inference/object_manager.py", "cutie/inference/object_info.py"
    ], {"torch": torch.__version__, "initial_temp_ids": initial, "before": before,
        "after": after, "survivor_stable_id": 42, "survivor_new_temp_id": new_tmp})


def scail(root):
    name = "scail_helpers.py"
    file = root / name
    tree = ast.parse(file.read_text(encoding="utf-8"))
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
              and node.name == "get_input_image_tensor")
    env = {"torch":torch, "np":np, "Image":Image}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(file), "exec"), env)
    prepare = env[fn.name]
    with contextlib.redirect_stdout(io.StringIO()):
        tensor = prepare(Image.new("RGB",(65,127),(0,128,255)), device="cpu")
        try:
            prepare(Image.new("RGB",(63,64)), device="cpu")
        except ValueError as err:
            small = type(err).__name__
        else:
            small = "accepted"
    assert tuple(tensor.shape) == (1,3,64,64) and small == "ValueError"
    channels = tensor[0,:,0,0].tolist()
    assert np.allclose(channels, [-1,1/255,1], atol=1e-7)
    save(root, "scail", [name], {
        "torch": torch.__version__, "source_wh": [65,127], "output_wh": [64,64],
        "normalized_example_rgb": channels, "sub_64_pixel_edge": small,
    })


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows tensor and object-ID probes.")
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder.resolve()
    cutie(folder)
    scail(folder)
