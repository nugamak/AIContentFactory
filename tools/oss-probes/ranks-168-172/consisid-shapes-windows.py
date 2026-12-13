import argparse
import ast
import hashlib
import json
from pathlib import Path
import platform

import cv2
import numpy as np
import torch


def run(root):
    path = root / "consisid_utils.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {"resize_numpy_image_long", "img2tensor"}
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    env = {"torch":torch, "cv2":cv2}
    exec(compile(ast.Module(body=functions,type_ignores=[]),str(path),"exec"),env)
    img = np.empty((48,64,3), dtype=np.uint8)
    img[...] = [5,17,220]
    resized = env["resize_numpy_image_long"](img,32)
    tensor = env["img2tensor"](resized)
    rgb = tensor[:,0,0].tolist()
    extreme = np.zeros((1,4096,3),dtype=np.uint8)
    try:
        env["resize_numpy_image_long"](extreme,32)
    except cv2.error:
        raised = True
    else:
        raised = False
    assert tuple(tensor.shape) == (3,24,32) and rgb == [220,17,5] and raised
    result = {
        "platform":platform.platform(), "torch":torch.__version__, "opencv":cv2.__version__,
        "source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
        "synthetic_tensor_shape":list(tensor.shape), "rgb":rgb,
        "extreme_aspect_triggered_opencv_error":raised,
    }
    (root/"consisid-result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run pinned image transforms on authored colors only.")
    cli.add_argument("folder", type=Path)
    run(cli.parse_args().folder.resolve())
