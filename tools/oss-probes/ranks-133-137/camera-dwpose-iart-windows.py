import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import cv2
import numpy as np
import torch


def read_source(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(root, name, source, result):
    result.update(source_sha256=digest(root / source), platform=platform.platform(),
                  python=platform.python_version())
    (root / f"{name}-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(name, json.dumps(result))


def camera(root):
    source = "pose_utils.py"
    exact = read_source(root / source)
    controls = exact.parse_pose_string("w-2, right-30, w-3")
    pose = np.stack(exact.generate_camera_trajectory_local(controls))
    expected = [0.24, 0.0, 0.16]
    assert pose.shape == (36, 4, 4)
    assert np.allclose(pose[-1, :3, 3], expected, atol=1e-12)
    until_turn = pose[2:33, :3, 3]
    assert np.max(np.abs(until_turn - [0.0, 0.0, 0.16])) < 1e-12
    a = exact.parse_pose_string("w-0.99")
    b = exact.parse_pose_string("w-1.99")
    assert len(a) == 0 and len(b) == 1
    write(root, "camera", source, {
        "numpy": np.__version__, "torch": torch.__version__,
        "frames_including_origin": len(pose),
        "end_xyz": pose[-1, :3, 3].tolist(),
        "max_position_error": np.max(np.abs(pose[-1, :3, 3] - expected)).item(),
        "fractional_latent_counts": [len(a), len(b)],
    })


def dwpose(root):
    source = "dwpose-util.py"
    exact = read_source(root / source)
    candidate = np.array([[0.25, 0.5], [0.75, 0.5]])
    subset = np.full((1, 18), -1)
    subset[0, 1:3] = [0, 1]
    blank = np.zeros((90, 160, 3), dtype=np.uint8)
    drawn = exact.draw_bodypose(blank.copy(), candidate, subset)
    nonzero = np.any(drawn != 0, axis=2)
    ys, xs = np.where(nonzero)
    bounds = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    assert bounds == [36, 41, 124, 49], bounds
    assert np.all(drawn[45, 80] == [153, 0, 0]), drawn[45, 80]
    subset[0, 1:3] = -1
    missing = exact.draw_bodypose(blank.copy(), candidate, subset)
    assert not missing.any()
    base = np.full_like(blank, 100)
    base_render = exact.draw_bodypose(base, candidate, subset)
    assert np.all(base_render == 60)
    write(root, "dwpose", source, {
        "numpy": np.__version__, "opencv": cv2.__version__,
        "support_bounds_xmin_ymin_xmax_ymax": bounds,
        "nonzero_pixels": int(nonzero.sum()), "empty_joint_pixels": int(np.count_nonzero(missing)),
        "input_gray": 100, "empty_overlay_gray": 60,
    })


def motion(root):
    source = "check-frames.mjs"
    def event(name, value):
        return json.dumps({"type": "assistant", "message": {"content": [{
            "type": "tool_use", "name": name, "input": {"file_path": value}
        }]}})
    with tempfile.TemporaryDirectory(prefix="factory-motion-") as work:
        target = Path(work) / "fixture.jsonl"
        params = json.dumps({
            "tool_name": "Bash",
            "tool_input": {"command": "iart-save"},
            "transcript_path": str(target),
        })
        def check(events):
            target.write_text("\n".join(events), encoding="utf-8")
            return subprocess.run(
                ["node", str(root / source)], input=params, capture_output=True,
                text=True, timeout=10,
            ).returncode
        edit = event("Edit", "D:\\Fixture\\src\\Main.tsx")
        same = event("Read", "D:\\Fixture\\outputs\\current.png")
        unrelated = event("Read", "D:\\AnotherProject\\old-banner.png")
        missing, relevant, unrelated_result = check([edit]), check([edit, same]), check([edit, unrelated])
    assert [missing, relevant, unrelated_result] == [2, 0, 0]
    write(root, "motion", source, {
        "windows_edit_no_read_exit": missing,
        "synthetic_current_png_read_exit": relevant,
        "synthetic_other_project_png_read_exit": unrelated_result,
    })


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows component probes with authored fixtures.")
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder.resolve()
    camera(folder)
    dwpose(folder)
    motion(folder)
