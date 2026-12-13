import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import numpy as np


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def record(folder, name, filename, findings):
    findings.update(
        source_sha256=hashlib.sha256((folder / filename).read_bytes()).hexdigest(),
        windows=platform.platform(), python=platform.python_version()
    )
    write_json(folder / (name + "-result.json"), findings)
    print(name, json.dumps(findings))


def tiles(folder):
    source = "pipeline_mimicmotion.py"
    path = folder / source
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
        and node.name == "__call__"
        and any(isinstance(s, ast.Assign) and isinstance(s.value, ast.ListComp)
                and any(isinstance(t, ast.Name) and t.id == "indices" for t in s.targets)
                for s in node.body)
    )
    index = next(
        i for i, step in enumerate(function.body) if isinstance(step, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "indices" for t in step.targets)
    )
    leaf = compile(ast.Module(body=function.body[index:index + 2], type_ignores=[]), str(path), "exec")

    def get(length):
        env = {"num_frames": length, "tile_size": 16, "tile_overlap": 4}
        exec(leaf, env)
        groups = env["indices"]
        assert set.union(*(set(group) for group in groups)) == set(range(length))
        return [[part[0], part[1], part[-1]] for part in groups]

    forty = get(40)
    next_frame = get(41)
    try:
        get(8)
    except IndexError as error:
        small = type(error).__name__
    else:
        raise AssertionError("short path was expected to require caller validation")
    assert forty == [[0, 1, 15], [0, 13, 27], [0, 25, 39]]
    assert next_frame[-1] == [0, 26, 40]
    record(folder, "mimic", source, {
        "tile_size": 16, "tile_overlap": 4, "forty_frames_windows": forty,
        "forty_one_frames_windows": next_frame, "eight_frames": small,
        "scope": "Two exact scheduling statements from upstream; full pipeline not imported."
    })


def mtcnn(folder):
    source = "landmarks.py"
    path = folder / source
    spec = importlib.util.spec_from_file_location(path.stem, path)
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)

    class Fixture:
        def __init__(self):
            self.values = np.array([[0, .25, .5, .75, 1, 0, .25, .5, .75, 1]])

        def numpy(self):
            return self.values

    fixture = Fixture()
    absolute = api.adjust_landmarks(fixture, np.array([[0, 11, 21, 20, 40]]))
    assert np.array_equal(absolute, [[10, 12.5, 15, 17.5, 20, 20, 25, 30, 35, 40]])
    points = api.parse_landmarks(absolute[0])
    assert points["nose"] == [15, 30]
    assert fixture.values[0, 0] == 0
    try:
        api.parse_landmarks(np.ones(9))
    except IndexError as error:
        malformed = type(error).__name__
    else:
        raise AssertionError("short vector should have raised")
    record(folder, "mtcnn", source, {
        "numpy": np.__version__, "box_xyxy": [11, 21, 20, 40],
        "absolute_xy": absolute.tolist(), "nose": [int(v) for v in points["nose"]],
        "malformed_vector": malformed, "raw_inputs_unchanged": True
    })


def koubo(folder):
    source = "check_edit.py"
    with tempfile.TemporaryDirectory(prefix="factory-koubo-") as work:
        root = Path(work) / "Монтаж 2"
        root.mkdir()
        write_json(root / "tl.json", {"total": 6, "segs": [
            {"start": 2, "end": 6, "text": "кадр кадр", "chars": {"0": 2.4}}
        ]})
        doc = root / "edit.json"
        def run(*refs):
            write_json(doc, {"chapters": [
                {"at": at, "title": f"Beat {n}"} for n, at in enumerate(refs, 1)
            ]})
            return subprocess.run(
                [sys.executable, "-IBX", "utf8", str(folder / source), str(root)],
                capture_output=True, encoding="utf-8", timeout=10,
            )
        valid = run("1:кадр#2", "1:end")
        invalid_text = run("1:неизвестно")
        negative = run(-1)
        overrun = run(10)
    returns = [item.returncode for item in (valid, invalid_text, negative, overrun)]
    assert returns == [0, 1, 0, 0], returns
    record(folder, "koubo", source, {
        "duration": 6, "existing_text_second_occurrence_without_char_timestamp_exit": returns[0],
        "missing_phrase_exit": returns[1],
        "negative_absolute_time_exit": returns[2], "past_end_absolute_time_exit": returns[3]
    })


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows probes against three pinned components.")
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder.resolve()
    tiles(folder)
    mtcnn(folder)
    koubo(folder)
