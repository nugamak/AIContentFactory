"""Build the manifest for a manually acquired and reviewed local OpenEdit installation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from factory.backend.core.atomic import sha256_file
from factory.backend.core.ids import canonical_json
from factory.backend.review import openedit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "node", "chrome", "package"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--libraries", type=Path)
    args = parser.parse_args()
    def entry(path, digest):
        path = path.resolve(strict=True)
        return {"path": str(path), "sha256": digest(path)}
    info = {"schema": 1, "openedit": openedit.VERSION, "node": entry(args.node, sha256_file),
            "chrome": entry(args.chrome, sha256_file), "package": entry(args.package, openedit.tree_sha)}
    if args.libraries:
        info["libraries"] = entry(args.libraries, openedit.tree_sha)
    data = canonical_json(info).encode("utf-8")
    with args.output.open("xb") as target:
        target.write(data)
    expected = openedit.runtime_sha(args.output)
    try:
        openedit.runtime(args.output, expected, lambda: None)
    except openedit.OpenEditError:
        args.output.unlink()
        parser.exit(2, "OpenEdit did not pass the runtime and license notice checks.\n")
    print(f"Manifest SHA-256 {expected}")


if __name__ == "__main__":
    main()
