import argparse
import ast
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import tempfile


def record(root, name, files, findings):
    findings.update(platform=platform.platform(), python=platform.python_version())
    findings["sources"] = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}
    (root / f"{name}-result.json").write_text(json.dumps(findings, indent=2), encoding="utf-8")
    print(name, json.dumps(findings))


def words(root):
    path = root / "words.py"
    with tempfile.TemporaryDirectory(prefix="factory-word-timing-") as work:
        source = Path(work) / "Фраза с паузой.srt"
        source.write_text("1\n00:00:01,000 --> 00:00:03,000\nStart кадр\n", encoding="utf-8-sig")
        result = subprocess.run(
            [sys.executable, "-IBX", "utf8", str(path), str(source)],
            capture_output=True, encoding="utf-8", timeout=10, check=True,
        )
    predicted = [float(item.split(":")[0]) for item in result.stdout.split()]
    # Only the enclosing cue is supplied to the script. Its generated inner boundary
    # is compared against a separately authored text-timing control.
    authored = [1.0, 2.7]
    assert predicted == [1, 2.09]
    delta_ms = [round((p - a) * 1000) for p, a in zip(predicted, authored)]
    assert delta_ms == [0, -610], delta_ms
    record(root, "words", ["words.py"], {
        "known_word_starts": authored, "inferred_word_starts": predicted, "error_ms": delta_ms,
        "cue_bom": True, "cue_text": "Start кадр",
    })


def ovi(root):
    name = "processing_utils.py"
    t = ast.parse((root / name).read_text(encoding="utf-8"))
    dims = next(node for node in t.body if isinstance(node, ast.FunctionDef)
                and node.name == "snap_hw_to_multiple_of_32")
    env = {"math": math}
    exec(compile(ast.Module(body=[dims], type_ignores=[]), str(root / name), "exec"), env)
    snap = env[dims.name]
    standard = snap(1920, 1080)
    panorama = snap(10000, 1)
    assert standard == (960, 544)
    assert panorama == (72000, 32)
    try:
        snap(0, 1080)
    except ValueError:
        rejects_zero = True
    else:
        rejects_zero = False
    assert rejects_zero
    record(root, "ovi", [name], {
        "target_area": 720 * 720, "standard_wh": standard[::-1],
        "extreme_wh": panorama[::-1], "extreme_area_ratio": math.prod(panorama) / (720 * 720),
        "zero_height_rejected": rejects_zero, "scope": "Exact extracted stdlib function only.",
    })


def threeviz(root):
    path = "threeviz/scripts/blueprint_validation.py"
    sys.path.insert(0, str((root / path).parent))
    spec = importlib.util.spec_from_file_location("blueprint_validation", root / path)
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    with tempfile.TemporaryDirectory(prefix="factory-kit-") as work:
        scratch = Path(work)
        kit = scratch / upstream.SKILL / "templates/kits/demo.js"
        kit.parent.mkdir(parents=True)
        record_data = {"id": "test-kit", "asset": {
            "kind": "procedural-js", "path": "templates/kits/demo.js", "factory": "create"
        }}
        def check(text, cap=1000):
            kit.write_text(text, encoding="utf-8")
            try:
                upstream.validate_asset(record_data, scratch, cap=cap)
                return "accepted"
            except upstream.ContractError as error:
                return str(error)
        good = check("export function create() { return {}; }")
        no_export = check("export function other() { return {}; }")
        oversize = check("export function create() { return {}; }", cap=8)
        text_only = check("// Design note: export function create()\n")
    assert good == "accepted" and text_only == "accepted"
    assert no_export.endswith("module does not export create")
    assert oversize.endswith("over 8 bytes")
    record(root, "threeviz", [
        path, "threeviz/scripts/catalog_validation.py",
        "threeviz/skills/3dviz-pro-max/scripts/manifest_contract.py",
        "threeviz/skills/3dviz-pro-max/scripts/record_layout.py",
    ], {
        "exported_factory": good, "missing_factory": no_export, "oversize": oversize,
        "comment_with_factory_signature": text_only,
    })


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows probes against three pinned utilities.")
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder.resolve()
    words(folder)
    ovi(folder)
    threeviz(folder)
