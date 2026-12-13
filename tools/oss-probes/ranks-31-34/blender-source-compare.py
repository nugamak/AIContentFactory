"""Compare only the selected scene introspection methods in two pinned Blender addon files."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mit", type=Path)
parser.add_argument("gpl", type=Path)
args = parser.parse_args()
names = {"get_scene_info", "get_object_info", "_get_aabb"}


def selected(path):
    source = path.read_bytes()
    matches = {
        node.name: node for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.name in names
    }
    assert set(matches) == names
    return hashlib.sha256(source).hexdigest(), matches


old_hash, old = selected(args.mit)
new_hash, new = selected(args.gpl)
print(json.dumps({
    "mit_source_sha256": old_hash,
    "gpl_source_sha256": new_hash,
    "methods": {
        name: {
            "mit_line": old[name].lineno,
            "gpl_line": new[name].lineno,
            "ast_equal": ast.dump(old[name]) == ast.dump(new[name]),
        }
        for name in sorted(names)
    },
    "blender_execution": False,
}, indent=2))
