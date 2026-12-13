import argparse
import ctypes
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import time

import numpy as np


def write(folder, name, result):
    result.update(windows=platform.platform(), python=platform.python_version())
    (folder / f"{name}-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(name, json.dumps(result))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pose(folder):
    source = folder / "post_transforms.py"
    spec = importlib.util.spec_from_file_location("post_transforms", source)
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    center = np.array([200.0, 100.0])
    scale = np.array([1.0, 0.5])
    heatmap = np.array([[0, 0, .35, 7], [63, 31, .75, 6]], dtype=float)
    legacy = upstream.transform_preds(heatmap, center, scale, [64, 32])
    udp = upstream.transform_preds(heatmap, center, scale, [64, 32], use_udp=True)
    assert legacy.tolist() == [[100, 50, 1, 1], [296.875, 146.875, 1, 1]]
    assert np.allclose(udp, [[100, 50, 1, 1], [300, 150, 1, 1]])
    assert heatmap[0, 2:].tolist() == [.35, 7]
    write(folder, "vitpose", {
        "source_sha256": sha(source), "numpy": np.__version__, "legacy": legacy.tolist(),
        "udp": udp.tolist(), "right_bottom_edge_delta": (udp[-1, :2] - legacy[-1, :2]).tolist(),
        "confidence_and_tag_replaced_with_ones": True
    })


def language(folder):
    abi11 = folder / "wheel-only/tvm_ffi/lib"
    binary = folder / "wheel-only/xgrammar/xgrammar_bindings.dll"
    version_fail = subprocess_abi_probe(binary, abi11)
    assert version_fail == 127, version_fail
    abi16 = folder / "ffi16/tvm_ffi/lib"
    paths = [str(folder / "ffi16"), str(folder / "wheel-only")]
    sys.path[:0] = paths
    with os.add_dll_directory(str(abi16)):
        ctypes.WinDLL(str(binary))
        import xgrammar as xgr
        schema = {
            "type": "object", "additionalProperties": False,
            "properties": {"scenes": {
                "type": "array", "minItems": 3, "maxItems": 3, "items": {"type": "string"},
            }},
            "required": ["scenes"],
        }
        corpus = {
            "ru": '{"scenes":["Вход","Сцена","Финал"]}',
            "en": '{"scenes":["Intro","Scene","End"]}',
            "two": '{"scenes":["Intro","End"]}',
            "wrong_type": '{"scenes":["Intro",2,"End"]}',
            "additional_key": '{"scenes":["Intro","Scene","End"],"extra":1}',
            "unfinished": '{"scenes":["Intro"',
        }
        tokenizer = xgr.TokenizerInfo([bytes([n]) for n in range(1, 256)] + [b"<eos>"],
                                     stop_token_ids=[255])
        compiler = xgr.GrammarCompiler(tokenizer, max_threads=1)
        start = time.perf_counter_ns()
        compiled = compiler.compile_json_schema(schema)
        compile_ms = (time.perf_counter_ns() - start) / 1e6

        def match(text):
            matcher = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
            states = [matcher.accept_string(bytes([value])) for value in text.encode()]
            return all(states) and matcher.is_completed()

        results = {name: match(value) for name, value in corpus.items()}
        assert results == {"ru":True, "en":True, "two":False, "wrong_type":False,
                           "additional_key":False, "unfinished":False}, results
        elapsed = []
        for _ in range(30):
            start = time.perf_counter_ns()
            assert match(corpus["ru"])
            elapsed.append((time.perf_counter_ns() - start) / 1e6)
        write(folder, "xgrammar", {
            "xgrammar": importlib.metadata.version("xgrammar"),
            "ffi": importlib.metadata.version("apache-tvm-ffi"),
            "minimum_declared_ffi_version": "0.1.11",
            "minimum_ffi_load_winerror": version_fail,
            "xgrammar_whl_sha256": sha(next(folder.glob("xgrammar*.whl"))),
            "ffi_whl_sha256": sha(next(folder.glob("apache_tvm_ffi*.whl"))),
            "source_release_sha": "8f9a1279fdbed47739bd75b4099d1d059a1ce3e0",
            "matched": results, "compile_schema_ms": compile_ms,
            "ru_bytewise_p50_ms": statistics.median(elapsed), "sample_count": len(elapsed),
        })


def subprocess_abi_probe(binary, abi):
    import subprocess
    program = """import ctypes, os, sys
token = os.add_dll_directory(sys.argv[2])
try:
    ctypes.WinDLL(sys.argv[1])
except OSError as error:
    print(error.winerror)
"""
    result = subprocess.run([sys.executable, "-IB", "-c", program, str(binary), str(abi)],
                            check=True, text=True, capture_output=True, timeout=15)
    return int(result.stdout.strip()) if result.stdout.strip() else 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows ViTPose and XGrammar probes.")
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder.resolve()
    pose(folder)
    language(folder)
