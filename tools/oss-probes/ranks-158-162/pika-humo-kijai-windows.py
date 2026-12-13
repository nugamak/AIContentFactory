import argparse
import ast
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import platform
import sys

import torch


def import_leaf(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    upstream = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = upstream
    spec.loader.exec_module(upstream)
    return upstream


def result(root, name, filename, data):
    data.update(
        source_sha256=hashlib.sha256((root / filename).read_bytes()).hexdigest(),
        windows=platform.platform(), python=platform.python_version()
    )
    (root / f"{name}-result.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(name, json.dumps(data))


def pika(root):
    name = "pika_geometry.py"
    source = import_leaf(root / name)
    asked = 120
    bounds = [source.align_num_frames_down(asked), source.align_num_frames(asked)]
    assert bounds == [107, 124]
    ranges = [{
        "video_frames": count,
        "video_latents": source.video_latent_num_frames(count),
        "audio_latents": source.audio_latent_num_frames(count),
        "duration": count / source.FPS,
    } for count in bounds]
    assert [r["video_latents"] for r in ranges] == [32, 37]
    assert [r["audio_latents"] for r in ranges] == [178, 207]
    zero = source.latent_hw(0, 320)
    assert zero == (0, 20)
    result(root, "pika", name, {
        "requested_frames": asked, "fps": source.FPS,
        "legal_bounds": ranges, "zero_height_latents": list(zero)
    })


def humo(root):
    name = "audio_proj.py"
    source = import_leaf(root / name)
    torch.manual_seed(7)
    model = source.AudioProjModel(
        seq_len=2, blocks=2, channels=3, intermediate_dim=7, output_dim=4, context_tokens=2
    ).eval()
    embeddings = torch.arange(36, dtype=torch.float32).reshape(1, 3, 2, 2, 3) / 35
    modified = embeddings.clone()
    modified[:, 1] += .2
    with torch.inference_mode():
        baseline = model(embeddings)
        trial = model(modified)
    deltas = (baseline - trial).abs().amax(dim=(0, 2, 3))
    assert tuple(baseline.shape) == (1, 3, 2, 4)
    assert deltas[0] == 0 and deltas[1] > .01 and deltas[2] == 0, deltas
    result(root, "humo", name, {
        "torch": torch.__version__, "declared_input_shape": list(embeddings.shape),
        "output_shape": list(baseline.shape), "max_delta_per_frame": deltas.tolist(),
        "scope": "Toy random initializer. No trained tensors or sound, no model pipeline."
    })


def kijai(root):
    name = "kijai_nodes.py"
    path = root / name
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "Florence2toCoordinates")
    api = {"json": json}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), api)
    target = api[cls.name]()
    with contextlib.redirect_stdout(io.StringIO()):
        output, boxes = target.segment([{"bboxes":[[1, 2, 9, 8]]}], "", False)
        empty = target.segment([], "", False)
        try:
            target.segment([{"bboxes":[[1, 2, 9, 8]]}, {"bboxes":[]}], "0", True)
        except IndexError as error:
            missing = type(error).__name__
        else:
            missing = "accepted"
    points = json.loads(output)
    assert points == [{"x":5,"y":5}] and boxes == [[1,2,9,8]]
    assert len(empty) == 1 and missing == "IndexError"
    result(root, "kijai", name, {
        "nonempty_center_points": points, "nonempty_bboxes": boxes,
        "declared_outputs": len(target.RETURN_TYPES), "empty_actual_outputs": len(empty),
        "ragged_batch": missing, "scope":"Node leaf extracted without starting ComfyUI."
    })


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows model-free component checks.")
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder.resolve()
    pika(folder)
    humo(folder)
    kijai(folder)
