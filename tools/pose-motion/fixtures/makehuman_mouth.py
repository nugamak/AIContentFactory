"""Fit the two bundled CC0 MakeHuman system meshes to the hm08 speech poses."""
import base64
import hashlib
from pathlib import Path

import numpy as np


ASSETS = Path(__file__).with_name("assets") / "makehuman-mouth"
FILES = {
    "teeth_base.obj": "f55198069e55d360c4b4cc7ecb1cc292b2c7665753ab8b65eabf46a8783f2875",
    "teeth_base.mhclo": "9edc3deff3bb97a95c791878064dd069a74a38f95ea6d9707a9ba68d888b3b5c",
    "teeth.png": "d0afb57869c6fbb56b98f5efc4aec629ee7593e70d8dd2bfb9de923acfb65f43",
    "tongue01.obj": "12f4a6a9f85abae2ce3b4aa42d8119e1f679a437e0e89cb928ec68b29a7a1587",
    "tongue01.mhclo": "61d825899cd78ff3146fa1324118060cb44b095fae1427d408c199ade74e3c9e",
    "tongue01_diffuse.png": "3150be398e48e8ba1feac164c3143c16c0b2e959d9ffb6155f0171f59cfb4ea9",
}
PARTS = (("Teeth", "teeth_base", "teeth.png", .64), ("Tongue", "tongue01", "tongue01_diffuse.png", 1.))


def read_asset(name):
    data = (ASSETS / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != FILES[name]:
        raise ValueError(f"{name} differs from the verified MakeHuman system asset")
    return data


def bound_positions(coords, indices, weights):
    if indices.shape[1] == 1:
        return coords[indices[:, 0]]
    return (coords[indices] * weights[:, :, None]).sum(axis=1)


def fit(coords, indices, weights, offsets, scales):
    positions = bound_positions(coords, indices, weights)
    if indices.shape[1] == 1:
        return positions
    axes = np.arange(3)
    factors = np.abs(coords[scales[:, 0].astype(int), axes] - coords[scales[:, 1].astype(int), axes]) / scales[:, 2]
    return positions + offsets*factors


def oral_geometry(name, base, displacements, origin):
    obj = read_asset(name + ".obj").decode().splitlines()
    texcoords = np.array([line.split()[1:3] for line in obj if line.startswith("vt ")], dtype=np.float32)
    texcoords[:, 1] = 1 - texcoords[:, 1]  # OBJ and glTF have opposite texture V origins.
    triangles = []
    for line in obj:
        if line.startswith("f "):
            corners = [tuple(int(i)-1 for i in token.split("/")[:2]) for token in line.split()[1:]]
            triangles.extend((corners[0], corners[i], corners[i+1]) for i in range(1, len(corners)-1))
    pairs, indices = np.unique(np.asarray(triangles).reshape(-1, 2), axis=0, return_inverse=True)
    triangles = indices.reshape(-1, 3)
    header, rows = read_asset(name + ".mhclo").decode().split("\nverts 0\n")
    fields = {parts[0]: parts[1:] for line in header.splitlines() if (parts := line.split())}
    bindings = np.loadtxt(rows.splitlines(), ndmin=2)
    if len(bindings) != sum(line.startswith("v ") for line in obj):
        raise ValueError("Proxy bindings must cover every source vertex")
    direct = bindings.shape[1] == 1
    references = bindings[:, :1 if direct else 3].astype(int)
    scales = np.array([fields[axis + "_scale"] for axis in "xyz"], dtype=float)
    weights = bindings[:, 3:6]
    neutral = fit(base, references, weights, bindings[:, 6:9], scales)
    # Mesh sizing belongs to the neutral human. The teeth's Y ruler spans both
    # jaws; re-measuring it during speech stretches even the fixed upper arch.
    moved = [bound_positions(displacement, references, weights)/10 for displacement in displacements]
    # Keep common position indices for smooth normals across OBJ texture seams.
    return (neutral-origin)/10, pairs[:, 0], triangles, texcoords[pairs[:, 1]], moved


def interdental_tip(points):
    """Local lift and extension of the front blade, tapering to zero at the root and sides."""
    x, _, z = points.T
    front = np.clip(1 + (z - z.max()) / .027, 0, 1)
    centre = np.clip(1 - (x / .018)**2, 0, 1)
    weight = front**2 * (3 - 2*front) * centre**2
    return weight[:, None] * np.array([0., .007, .021])


def add_oral_meshes(doc, buf, base, displacements, origin, normals, *, shaped_th=False):
    doc["images"], doc["textures"] = [], []
    for label, name, texture, tint in PARTS:
        points, vertices, triangles, uv, targets = oral_geometry(name, base, displacements, origin)
        if label == "Tongue" and shaped_th:
            th = doc["meshes"][0]["extras"]["targetNames"].index("TH")
            targets[th] = targets[th] + interdental_tip(points)
        position_faces = vertices[triangles]
        neutral_normals = normals(points, position_faces)
        part = {"indices": buf.add(triangles, "SCALAR", indices=True), "material": len(doc["materials"]),
                "attributes": {"POSITION": buf.add(points[vertices], "VEC3", bounds=True),
                               "NORMAL": buf.add(neutral_normals[vertices], "VEC3"),
                               "TEXCOORD_0": buf.add(uv, "VEC2")}, "targets": []}
        if label == "Tongue":
            # The fixed portrait lights also illuminate the inside of the head. Bake a
            # cavity tint that falls off from the tongue tip towards the throat.
            depth = points[vertices, 2]
            front = (depth - depth.min()) / np.ptp(depth)
            shade = .15 + .40 * front**2
            part["attributes"]["COLOR_0"] = buf.add(np.repeat(shade[:, None], 3, axis=1), "VEC3")
        for delta in targets:
            normal_delta = normals(points+delta, position_faces)-neutral_normals
            part["targets"].append({"POSITION": buf.add(delta[vertices], "VEC3", bounds=True),
                                    "NORMAL": buf.add(normal_delta[vertices], "VEC3")})
        tex = len(doc["textures"])
        doc["images"].append({"name": texture, "uri": "data:image/png;base64," + base64.b64encode(read_asset(texture)).decode()})
        doc["textures"].append({"source": tex})
        doc["materials"].append({"name": label, "pbrMetallicRoughness": {"baseColorTexture": {"index": tex},
            "baseColorFactor": [tint, tint, tint, 1], "metallicFactor": 0, "roughnessFactor": .65}})
        idx = len(doc["nodes"])
        doc["nodes"].append({"mesh": len(doc["meshes"]), "name": label})
        doc["meshes"].append({"primitives": [part], "weights": [0]*len(targets), "extras": doc["meshes"][0]["extras"]})
        doc["scenes"][0]["nodes"].append(idx)
        doc["animations"][0]["channels"].append({"sampler": 0, "target": {"node": idx, "path": "weights"}})
