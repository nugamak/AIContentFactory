"""S1.3-A: byte-for-byte determinism of the selection core across runs, hash seeds, key orders, encodings, line endings
and operating systems, and the guard that keeps the core stdlib-only (DECISIONS S1.3-DETERMINISM, S1.3-POOL-IMMUTABLE,
S1.3-A-REVIEW-STDLIB).

``GOLDEN_*`` pin the configuration identity, the canonical pool and the first picks of one synthetic transcript. They are
integers all the way, so Windows and Ubuntu must reproduce them exactly (CI runs this file on both). They change ONLY when
``configs/selection.toml`` or the algorithm changes on purpose: re-pin them in the same commit and say why.
Re-pinned 2026-10-25 for S1.3-POOL-ID-RANK: the pool identity now commits to the rank algorithm, so the identity and the
candidate ids changed; everything else in the pool is byte-identical to the reviewed commit 1327d4a."""

from __future__ import annotations

import ast
import os
import random
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest
from selection_helpers import ROOT, config, long_doc, make_view

from factory.backend.selection.config import SelectionConfig, load_selection_config
from factory.backend.selection.pool import build_pool, dumps_pool, loads_pool, pool_sha256
from factory.backend.selection.rank import rank_pool

PACKAGE = ROOT / "factory" / "backend" / "selection"
GOLDEN_CONFIG = "01f0ecec20a8a6c022447fb4f59d80cb5db92babde413914081846457db7317b"
GOLDEN_IDENTITY = "452df9a29402c32ae5889a5c2a4a7956f3d65ac6e92208a9ff963a5e507afd12"
GOLDEN_POOL = "cb8a4654e31910ee93c49777ccb4494760a5ae8686fca5dd31791ce25728b017"
GOLDEN_PICKS = ["f7eedcf29c01619c365314bbd2411938", "90b2419f2b58fa1b8e6236dadaac580c", "26bbef2cb705d6de948dfdf79cf2e23e"]
GOLDEN_SIZE = 24565            # bytes of the canonical pool
GOLDEN_CANDIDATES = 21


def golden_pool():
    return build_pool(make_view(long_doc(seed=7, minutes=12)), config())


def test_the_golden_pool_is_the_same_on_every_platform():
    cfg = config()
    pool = golden_pool()
    data = dumps_pool(pool)
    assert cfg.identity() == GOLDEN_CONFIG, "the selection configuration changed: re-pin deliberately (S1.3-GOLDEN)"
    assert pool["pool_identity"] == GOLDEN_IDENTITY
    assert pool_sha256(pool) == GOLDEN_POOL, "the canonical pool changed: re-pin deliberately (S1.3-GOLDEN)"
    assert len(data) == GOLDEN_SIZE and pool["stats"]["pool_size"] == GOLDEN_CANDIDATES
    assert [p.candidate_id for p in rank_pool(pool, 3)] == GOLDEN_PICKS


def test_the_unicode_database_is_the_one_the_normal_forms_were_pinned_with():
    # NFC, casefold and the character categories behind tokens and labels are defined by this version; a newer Python
    # could change them for new characters, so a different version must be reviewed (and the goldens re-pinned) on purpose
    assert unicodedata.unidata_version == "14.0.0"


def test_repeated_runs_give_identical_bytes():
    first = dumps_pool(golden_pool())
    for _ in range(3):
        assert dumps_pool(golden_pool()) == first
    assert loads_pool(first) == golden_pool()


CHILD = """
import sys
sys.path.insert(0, {tests!r})
from selection_helpers import config, long_doc, make_view
from factory.backend.selection.pool import build_pool, pool_sha256
sys.stdout.write(pool_sha256(build_pool(make_view(long_doc(seed=7, minutes=12)), config())))
"""


def run_child(extra_env):
    env = {k: v for k, v in os.environ.items() if k not in {"PYTHONHASHSEED", "PYTHONUTF8", "PYTHONIOENCODING"}}
    env.update(extra_env)
    env["PYTHONPATH"] = str(ROOT)
    done = subprocess.run([sys.executable, "-c", CHILD.format(tests=str(ROOT / "tests"))], cwd=ROOT, env=env,
                          capture_output=True, timeout=300, check=False)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-2000:]
    return done.stdout.decode("ascii")


@pytest.mark.parametrize("env", [
    {"PYTHONHASHSEED": "0"},
    {"PYTHONHASHSEED": "1"},
    {"PYTHONHASHSEED": "271828"},
    {"PYTHONHASHSEED": "random"},
    {"PYTHONHASHSEED": "7", "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1251"},
    {"PYTHONHASHSEED": "99", "PYTHONUTF8": "1", "LC_ALL": "C"},
], ids=lambda e: ",".join(f"{k}={v}" for k, v in sorted(e.items())))
def test_the_hash_seed_the_encoding_and_the_locale_do_not_reach_the_pool(env):
    assert run_child(env) == GOLDEN_POOL


def shuffled(value, rng):
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {key: shuffled(inner, rng) for key, inner in items}
    if isinstance(value, list):
        return [shuffled(inner, rng) for inner in value]
    return value


def test_the_order_of_mapping_keys_in_the_inputs_does_not_change_the_pool():
    rng = random.Random(5)
    cfg = config()
    doc = long_doc(seed=7, minutes=12)
    for _ in range(4):
        other_cfg = SelectionConfig.from_payload(shuffled(cfg.payload(), rng), expected_sha256=cfg.identity())
        pool = build_pool(make_view(shuffled(doc, rng)), other_cfg)
        assert pool_sha256(pool) == GOLDEN_POOL
        assert dumps_pool(shuffled(pool, rng)) == dumps_pool(pool)


def test_the_line_endings_of_the_configuration_file_do_not_change_its_identity(tmp_path):
    text = (ROOT / "configs" / "selection.toml").read_bytes().replace(b"\r\n", b"\n")
    for name, data in (("lf.toml", text), ("crlf.toml", text.replace(b"\n", b"\r\n"))):
        path = tmp_path / name
        path.write_bytes(data)
        assert load_selection_config(path).identity() == GOLDEN_CONFIG, name


STDLIB_CHILD = """
import importlib, pkgutil, sys
before = set(sys.modules)
import factory.backend.selection as package
names = sorted(info.name for info in pkgutil.iter_modules(package.__path__))
for name in names:
    importlib.import_module("factory.backend.selection." + name)
loaded = sorted(set(sys.modules) - before)
own = ("factory", "factory.backend", "factory.backend.selection")
foreign = [m for m in loaded if m.split(".")[0] not in sys.stdlib_module_names
           and m not in own and not m.startswith("factory.backend.selection.")]
sys.stdout.write(",".join(names) + "|" + ",".join(foreign))
"""


def test_the_selection_package_imports_nothing_but_the_standard_library():
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    done = subprocess.run([sys.executable, "-c", STDLIB_CHILD], cwd=ROOT, env=env, capture_output=True, timeout=300,
                          check=False)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-2000:]
    names, foreign = done.stdout.decode("ascii").split("|")
    assert set(names.split(",")) >= {"config", "transcript_view", "boundaries", "cohesion", "windows", "features", "pool",
                                     "rank"}
    assert foreign == "", f"the selection package loaded non-stdlib modules: {foreign}"


def test_the_selection_modules_stay_light_and_free_of_compute_libraries():
    code = ("import sys, factory.backend.selection.pool, factory.backend.selection.rank;"
            "heavy = {'numpy', 'faster_whisper', 'ctranslate2', 'torch', 'onnxruntime', 'scipy'};"
            "sys.stdout.write(','.join(sorted(heavy & {m.split('.')[0] for m in sys.modules})))")
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, timeout=300, check=False)
    assert done.returncode == 0 and done.stdout == b"", done.stderr.decode("utf-8", "replace")[-1000:]


# ---- a static guard over the package source -------------------------------------------------------------------------

ALLOWED_IMPORTS = {"__future__", "bisect", "collections", "dataclasses", "functools", "hashlib", "json", "math", "pathlib",
                   "re", "tomllib", "types", "typing", "unicodedata"}      # stdlib only, and nothing that reads the clock
OWN_PACKAGE = "factory.backend.selection"
FORBIDDEN_CALLS = {"hash", "id", "float", "eval", "exec", "compile", "open", "input", "__import__", "vars", "globals"}
SET_MAKERS = {"set", "frozenset"}


def is_set_expression(node):
    return isinstance(node, (ast.Set, ast.SetComp)) or (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in SET_MAKERS)


def violations(source, filename="<module>"):
    """Everything in ``source`` that could make the result depend on randomness, time, hashing or float arithmetic."""
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        where = f"{filename}:{getattr(node, 'lineno', 0)}"
        if isinstance(node, ast.Import):
            found += [f"{where} imports {a.name}" for a in node.names if a.name.split(".")[0] not in ALLOWED_IMPORTS]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            inside = node.level > 0 or module == OWN_PACKAGE or module.startswith(OWN_PACKAGE + ".")
            if not inside and module.split(".")[0] not in ALLOWED_IMPORTS:
                found.append(f"{where} imports from {module}")
            if node.module == "math" and any(a.name != "isqrt" for a in node.names):
                found.append(f"{where} imports a float function from math")
        elif isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            found.append(f"{where} has a float literal")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Pow)):
            found.append(f"{where} uses / or ** (float arithmetic)")
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, (ast.Div, ast.Pow)):
            found.append(f"{where} uses /= or **=")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_CALLS:
                found.append(f"{where} calls {node.func.id}()")
            if node.func.id == "round" and not filename.endswith("transcript_view.py"):
                found.append(f"{where} calls round() outside the ASR boundary")
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "math" \
                and node.attr != "isqrt":
            found.append(f"{where} uses math.{node.attr}")
    found += set_iterations(tree, filename)
    return found


def set_iterations(tree, filename):
    """Iterating (or converting to a sequence) a set whose order is not fixed by ``sorted``."""
    found = []
    for scope in [tree, *[n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]]:
        set_names = set()
        for node in ast.walk(scope):
            if isinstance(node, ast.Assign) and is_set_expression(node.value):
                set_names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
            elif isinstance(node, ast.AnnAssign) and node.value is not None and is_set_expression(node.value) \
                    and isinstance(node.target, ast.Name):
                set_names.add(node.target.id)

        def unordered(expr):
            return is_set_expression(expr) or (isinstance(expr, ast.Name) and expr.id in set_names)

        for node in ast.walk(scope):
            where = f"{filename}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, (ast.For, ast.AsyncFor)) and unordered(node.iter):
                found.append(f"{where} iterates a set")
            elif isinstance(node, ast.comprehension) and unordered(node.iter):
                found.append(f"{where} iterates a set in a comprehension")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in {"list", "tuple", "iter", "next"} and node.args and unordered(node.args[0]):
                found.append(f"{where} turns a set into a sequence without sorting")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "pop" \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id in set_names and not node.args:
                found.append(f"{where} pops an arbitrary element of a set")
    return sorted(set(found))


def package_sources():
    paths = sorted(PACKAGE.glob("*.py"))
    assert {p.name for p in paths} >= {"config.py", "transcript_view.py", "boundaries.py", "cohesion.py", "windows.py",
                                        "features.py", "pool.py", "rank.py"}
    return paths


@pytest.mark.parametrize("path", package_sources(), ids=lambda p: p.name)
def test_the_package_source_uses_no_randomness_time_hashing_floats_or_set_order(path):
    assert violations(path.read_text(encoding="utf-8"), str(path)) == []


def test_the_allowed_imports_are_standard_library_modules():
    assert ALLOWED_IMPORTS <= set(sys.stdlib_module_names)


def test_the_static_guard_catches_what_it_is_meant_to_catch():
    bad = "\n".join([
        "import random", "import numpy as np", "from time import time", "import os",
        "import pydantic", "from sqlalchemy import select", "from factory.backend.asr.transcript import SCHEMA",
        "import factory.backend.pipeline.artifacts", "from faster_whisper import WhisperModel",
        "x = 1 / 2", "y = 2 ** 3", "z = 0.5", "w = hash('a')", "v = float(3)", "u = round(2.5)",
        "import math", "t = math.log(3)", "s = {1, 2}", "for a in s: pass", "for b in {3, 4}: pass",
        "q = [c for c in set([1])]", "r = list(s)", "s.pop()", "from math import sqrt",
    ])
    messages = violations(bad, "bad.py")
    for needle in ("imports random", "imports numpy", "imports from time", "imports os", "imports pydantic",
                   "imports from sqlalchemy", "imports from factory.backend.asr", "imports factory.backend.pipeline",
                   "imports from faster_whisper", "float literal", "/ or **",
                   "calls hash()", "calls float()", "round() outside", "math.log", "iterates a set", "comprehension",
                   "without sorting", "pops an arbitrary", "float function from math"):
        assert any(needle in m for m in messages), needle
    good = "\n".join(["from math import isqrt", "s = {1, 2}", "for a in sorted(s): pass", "t = tuple(sorted(s))",
                      "n = isqrt(10) // 3", "ok = 3 in s", "from factory.backend.selection.config import ALGO_VERSION",
                      "from types import MappingProxyType"])
    assert violations(good, "good.py") == []
    assert Path(PACKAGE / "pool.py").exists()
