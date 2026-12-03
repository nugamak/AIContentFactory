"""Export an animated glTF portrait from separately provided CC0 mesh and viseme targets."""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import tempfile
import wave

import numpy as np

from makehuman_mouth import add_oral_meshes
from piper_cues import read_track


BASE_BLOB = "d26635e9326e3cca30778fd7b9c00062b03cce09"
TARGETS = {
    "A": ("PP", "ec52198c546135b34b1e7859252a69d58f148908"),
    "B": ("I", "c52f6f55c08fbe2f303f2e628253b90f188008ca"),
    "C": ("E", "76115e14fbbc730da81b360a6331b210efc0aaff"),
    "D": ("aa", "e4207f48d21d01b8252c871253beacff1639b02c"),
    "E": ("O", "19e74aa4761f775c8ef8351414a3c8aec9cfb540"),
    "F": ("U", "3843ab2349c0f02f57ede246d709a5dcfe5819f8"),
}
ORIGIN = np.array([0, 7.0, 1.0], dtype=np.float32)
CONSONANTS = {
    "G": ("FF", "e60a906d48eb2cbe817b5ba6c0f4310e9f23a992"),
    "H": ("TH", "3105ce6bf0e3f76820934955567ade24d3a117c8"),
    "I": ("DD", "83dfb01e2679a4977c34ed461583bda46239f192"),
    "J": ("nn", "8646edc27fd0ba89ca4b9a13810617d8676454c2"),
}
PHONE_SHAPES = {"legacy": {}, "ff": {"f": "G", "v": "G"},
               "ff-th": {"f": "G", "v": "G", "θ": "H", "ð": "H"}}
PHONE_SHAPES["ff-th-dd"] = {**PHONE_SHAPES["ff-th"], "t": "I", "d": "I"}
PHONE_SHAPES["ff-th-dd-nn"] = {**PHONE_SHAPES["ff-th-dd"], "n": "J"}


def pinned_text(path, blob):
    data = path.read_bytes()
    if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != blob:
        raise ValueError(f"{path.name} differs from its pinned upstream asset")
    return data.decode("utf-8").splitlines()


def portrait_geometry(directory, targets=TARGETS):
    positions, body = [], []
    eye_joints = {"joint-l-eye": set(), "joint-r-eye": set()}
    group = ""
    for line in pinned_text(directory / "base.obj", BASE_BLOB):
        if line.startswith("v "):
            positions.append([float(n) for n in line.split()[1:]])
        elif line.startswith("g "):
            group = line[2:].strip()
        elif line.startswith("f "):
            vertices = [int(token.split("/")[0]) - 1 for token in line.split()[1:]]
            if group in eye_joints:
                eye_joints[group].update(vertices)
            elif group == "body" and any(positions[i][1] > 4.40 for i in vertices):
                body.extend((vertices[0], vertices[j], vertices[j+1]) for j in range(1, len(vertices)-1))
    vertices = np.asarray(positions, dtype=np.float32)
    keep, indices = np.unique(body, return_inverse=True)
    # MakeHuman stores decimetres and glTF stores metres. Both use a Y-up frame.
    points = (vertices[keep] - ORIGIN) / 10
    points[:, 1] = np.maximum(points[:, 1], (4.40 - ORIGIN[1]) / 10)
    eyes = [(vertices[sorted(joint)].mean(axis=0) - ORIGIN) / 10 for joint in eye_joints.values()]
    displacements = []
    for code, (name, blob) in targets.items():
        source = Path(__file__).with_name("assets") / "makehuman-visemes" if code in CONSONANTS else directory
        rows = np.loadtxt(pinned_text(source / f"viseme_{name}.target", blob))
        delta = np.zeros(vertices.shape, dtype=np.float64)
        delta[rows[:, 0].astype(int)] = rows[:, 1:]
        displacements.append(delta)
    # Retain the float64 division of the parsed target rows for historical skin-only replays.
    return points, indices.reshape(-1, 3), eyes, keep, vertices, displacements


def normals(points, triangles):
    a, b, c = points[triangles].transpose(1, 0, 2)
    face = np.cross(b - a, c - a)
    result = np.zeros_like(points)
    for corner in triangles.T:
        np.add.at(result, corner, face)
    return result / np.maximum(np.linalg.norm(result, axis=1, keepdims=True), 1e-12)


def eye_geometry():
    # A closed sphere with concentric iris and pupil rings facing the camera.
    rings = [0, .13, .16, .38, .41, .5, .8, 1.2, 1.7, 2.2, 2.7, math.pi]
    points, colors, triangles = [], [], []
    sides = 48
    for row, theta in enumerate(rings):
        for col in range(sides):
            phi = 2 * math.pi * col / sides
            points.append([math.sin(theta)*math.cos(phi), math.sin(theta)*math.sin(phi), math.cos(theta)])
            colors.append((.014, .02, .024) if theta <= .13 else
                          (.07, .20, .19) if theta <= .38 else (.68, .68, .59))
            if row:
                a = (row-1)*sides + col
                b = (row-1)*sides + (col+1) % sides
                if row > 1:
                    triangles.append((a, b+sides, b))
                if row < len(rings)-1:
                    triangles.append((a, a+sides, b+sides))
    return np.array(points, dtype=np.float32), colors, triangles


class GltfBuffer:
    def __init__(self):
        self.data = bytearray()
        self.views = []
        self.accessors = []

    def add(self, values, kind, *, indices=False, bounds=False):
        array = np.asarray(values, dtype="<u2" if indices else "<f4")
        self.data.extend(b"\0" * (-len(self.data) % 4))
        self.views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": array.nbytes})
        if indices or kind in ("VEC2", "VEC3"):
            self.views[-1]["target"] = 34963 if indices else 34962
        self.data.extend(array.tobytes())
        components = {"VEC3": 3, "VEC2": 2, "SCALAR": 1}[kind]
        rows = array.reshape(-1, components)
        accessor = {"bufferView": len(self.views)-1, "componentType": 5123 if indices else 5126,
                    "type": kind, "count": len(rows)}
        if bounds:
            accessor.update(min=rows.min(axis=0).tolist(), max=rows.max(axis=0).tolist())
        self.accessors.append(accessor)
        return len(self.accessors)-1


def speech_keyframes(shapes, blend, targets=TARGETS):
    def pose(code):
        return [float(code == target) for target in targets]

    if not blend:
        keys = [0] + [i for i in range(1, len(shapes)) if shapes[i] != shapes[i-1]] + [len(shapes)]
        return np.asarray(keys)/24, [pose(shapes[i]) if i < len(shapes) else pose("X") for i in keys], "STEP"

    # Keep rest and bilabial closures exact. For other frames, share a quarter of the
    # weight with each neighbour, then interpolate continuously between frame centres.
    frames = np.asarray([pose(shape) for shape in shapes])
    padded = np.pad(frames, ((1, 1), (0, 0)), mode="edge")
    mixed = (padded[:-2] + 2*frames + padded[2:])/4
    protected = np.isin(shapes, ["A", "X"])
    mixed[protected] = frames[protected]
    centres = (np.arange(len(frames)) + .5)/24
    times = np.r_[0, centres, len(frames)/24]
    return times, np.vstack((mixed[0], mixed, pose("X"))), "LINEAR"


def animated_portrait(directory, shapes, blend=False, mouth=True, *, consonants="legacy", upstream_th=False):
    targets = {**TARGETS, **{c: CONSONANTS[c] for c in dict.fromkeys(PHONE_SHAPES[consonants].values())}}
    points, triangles, eyes, keep, base, displacements = portrait_geometry(directory, targets)
    base_normals = normals(points, triangles)
    buf = GltfBuffer()
    face = {"attributes": {"POSITION": buf.add(points, "VEC3", bounds=True),
                           "NORMAL": buf.add(base_normals, "VEC3")},
            "indices": buf.add(triangles, "SCALAR", indices=True), "material": 0, "targets": []}
    for full_delta in displacements:
        delta = (full_delta[keep] / 10).astype(np.float32)
        face["targets"].append({"POSITION": buf.add(delta, "VEC3", bounds=True),
                                "NORMAL": buf.add(normals(points+delta, triangles)-base_normals, "VEC3")})
    sphere, colors, eye_triangles = eye_geometry()
    eye = {"attributes": {"POSITION": buf.add(sphere*.0162, "VEC3", bounds=True),
                          "NORMAL": buf.add(sphere, "VEC3"), "COLOR_0": buf.add(colors, "VEC3")},
           "indices": buf.add(eye_triangles, "SCALAR", indices=True), "material": 1}
    clock, poses, interpolation = speech_keyframes(shapes, blend, targets)
    times = buf.add(clock, "SCALAR", bounds=True)
    weights = buf.add(poses, "SCALAR")
    asset = {"version": "2.0", "generator": "AI Content Factory",
             "copyright": "MakeHuman Community CC0 basemesh and extra-targets visemes"}
    doc = {"asset": asset, "scene": 0, "scenes": [{"nodes": [0, 1, 2]}],
            "nodes": [{"mesh": 0, "name": "Portrait"}] + [{"mesh": 1, "translation": eye.tolist()} for eye in eyes],
            "meshes": [{"primitives": [face], "weights": [0]*len(targets),
                        "extras": {"targetNames": [name for name, _ in targets.values()]}}, {"primitives": [eye]}],
            "materials": [{"name": "Terracotta", "pbrMetallicRoughness": {"baseColorFactor": [.60, .30, .18, 1],
                           "metallicFactor": 0, "roughnessFactor": .74}},
                          {"name": "Eyes", "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": .38}}],
            "animations": [{"name": "Speech", "samplers": [{"input": times, "output": weights, "interpolation": interpolation}],
                            "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}],
            "buffers": [], "bufferViews": buf.views, "accessors": buf.accessors}
    if mouth:
        add_oral_meshes(doc, buf, base, displacements, ORIGIN, normals, shaped_th="H" in targets and not upstream_th)
        asset["copyright"] += ", teeth_base and tongue01 system assets"
    doc["buffers"] = [{"byteLength": len(buf.data),
                       "uri": "data:application/octet-stream;base64," + base64.b64encode(buf.data).decode()}]
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("alignment", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--blend", action="store_true", help="Blend adjacent speech poses while preserving closures")
    parser.add_argument("--skin-only", action="store_true", help="Reproduce the earlier portrait without oral meshes")
    parser.add_argument("--consonants", choices=PHONE_SHAPES,
                        help="Choose the fitted rig's consonants. The default adds FF for f/v.")
    parser.add_argument("--upstream-th", action="store_true", help="Replay the original MakeHuman tongue motion for TH")
    parser.add_argument("--seconds", type=int, choices=range(1, 61), metavar="1..60",
                        help="Hold the resting pose after the spoken line to fill the requested shot")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output directory")
    digest = hashlib.sha256(args.audio.read_bytes()).hexdigest()
    with wave.open(str(args.audio), "rb") as wav:
        frames = math.ceil(wav.getnframes()*24 / wav.getframerate())
    if not 1 <= frames <= 24*60:
        parser.error("Choose a take of up to one minute")
    if args.seconds is not None:
        if args.seconds*24 < frames:
            parser.error("The requested shot would truncate speech")
        frames = args.seconds*24
    profile = args.consonants or ("legacy" if args.skin_only else "ff")
    shapes, timing = read_track(args.alignment, args.audio, digest, frames, phone_shapes=PHONE_SHAPES[profile])
    gltf = animated_portrait(args.assets, shapes, args.blend, not args.skin_only,
                             consonants=profile, upstream_th=args.upstream_th)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        stage = Path(tmp) / "take"
        stage.mkdir()
        model = stage / "portrait.gltf"
        model.write_text(json.dumps(gltf, separators=(",", ":")), encoding="utf-8")
        receipt = {"fps": 24, "frames": frames, "shapes": "".join(shapes), "wav_sha256": digest,
                   "gltf_sha256": hashlib.sha256(model.read_bytes()).hexdigest(), **timing}
        if args.blend:
            receipt["articulation"] = "blend"
        if profile != "legacy":
            receipt["consonants"] = profile
        if not args.skin_only:
            receipt["mouth_assets"] = ["teeth_base", "tongue01"]
            if "H" in PHONE_SHAPES[profile].values() and not args.upstream_th:
                receipt["th_tongue_tip"] = True
        (stage/"receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        stage.rename(args.output)
    print(args.output / "portrait.gltf")


if __name__ == "__main__":
    main()
