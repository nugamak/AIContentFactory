"""Run only two reviewed speaker-overlap definitions from pinned WhisperX."""
import __future__
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

path = Path(sys.argv[1])
raw = path.read_bytes()
digest = hashlib.sha256(raw).hexdigest()
assert digest == "489d4f9ad7419cb2aed26409c5fd8c49ae2d57cb5647c621c8d4613bed1e7f85"
tree = ast.parse(raw)
members = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef))
           and node.name in {"IntervalTree", "assign_word_speakers"}]
assert {node.name for node in members} == {"IntervalTree", "assign_word_speakers"}
namespace = {"np": np, "pd": pd}
isolated = compile(ast.Module(body=members, type_ignores=[]), path.name, "exec", flags=__future__.annotations.compiler_flag)
exec(isolated, namespace)

fixture = {"segments": [{"start": 0.0, "end": 5.0, "words": [
    {"word": "tie", "start": 1.5, "end": 1.9},
    {"word": "second", "start": 1.9, "end": 2.4},
    {"word": "gap", "start": 3.4, "end": 3.8},
    {"word": "untimed"},
]}]}
turns = pd.DataFrame([(0.0, 2.0, "A"), (1.25, 3.0, "B"), (4.0, 5.0, "C")],
                     columns=["start", "end", "speaker"])


def assigned(fill):
    document = deepcopy(fixture)
    result = namespace["assign_word_speakers"](turns, document, fill_nearest=fill)
    assert result is document
    return [word.get("speaker") for word in result["segments"][0]["words"]]


overlap, nearest = assigned(False), assigned(True)
assert overlap == ["A", "B", None, None]
assert nearest == ["A", "B", "C", None]
print(json.dumps({
    "source_sha256": digest,
    "word_order": ["equal-overlap", "dominant-overlap", "gap", "untimed"],
    "overlap_only": overlap, "with_nearest": nearest, "mutates_input": True, "loaded_models": False,
}, indent=2))
