"""Compare Factory's actor-facing prompt cue with the pinned Open Story helper."""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

from factory.backend.creative.compiler import actor_facing
from factory.backend.creative.contracts import StageActor, StagePoint


SOURCE_SHA256 = "c74a532288d30a1f1885055d783def90e6a560154a20ad4e3442faaefcdf1b39"
SOURCE_PREFIXES = ("const wrapA=", "const rotTo=", "const toward=")


def fixtures():
    pairs = [((-2, 0), (0, 1)), ((1, 0), (0, 1)), ((0, 0), (0, 4)), ((0, 0), (0, -4)),
             ((0, 0), (4, 0)), ((0, 0), (-4, 0)), ((2, -3), (3, -4))]
    for (x, z), (camera_x, camera_z) in pairs:
        for degrees in range(360):
            yield {"x": x, "z": z, "degrees": degrees, "camera_x": camera_x, "camera_z": camera_z}
    for radians in (0.6999, 0.7001, 2.3999, 2.4001):
        yield {"x": 0, "z": 0, "degrees": 0, "camera_x": math.sin(radians), "camera_z": math.cos(radians)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="app-core.js from the pinned Open Story revision")
    source = parser.parse_args().upstream.read_bytes()
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        parser.error("The source SHA-256 differs from the pinned app-core.js")
    declarations = [line for line in source.decode("utf-8").splitlines() if line.startswith(SOURCE_PREFIXES)]
    if len(declarations) != len(SOURCE_PREFIXES):
        parser.error("The expected Open Story declarations are missing")
    probe = "\n".join(declarations) + """
const fixtures = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const results = fixtures.map(({x,z,degrees,camera_x,camera_z}) =>
  toward({x,z,rot:degrees * Math.PI / 180}, camera_x,camera_z,"front","back","side"));
console.log(JSON.stringify(results));
"""
    cases = list(fixtures())
    upstream = json.loads(subprocess.run(["node", "-e", probe], input=json.dumps(cases),
                                        capture_output=True, check=True, text=True).stdout)
    if len(upstream) != len(cases):
        raise AssertionError("Open Story returned an unexpected number of cues")
    for case, expected in zip(cases, upstream, strict=True):
        actor = StageActor(x=case["x"], z=case["z"], facing_deg=case["degrees"])
        camera = StagePoint(x=case["camera_x"], z=case["camera_z"])
        actual = actor_facing(actor, camera)
        if actual != expected:
            raise AssertionError(f"{case}: Open Story returned {expected}, Factory returned {actual}")
    print(f"{len(cases)} actor-facing comparisons matched")


if __name__ == "__main__":
    main()
