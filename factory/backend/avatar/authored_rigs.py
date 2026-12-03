"""Versioned authored rig assets. The original Mira executor remains byte-pinned."""
import hashlib
import json
from pathlib import Path

TAVI = "tavi/1"
GEOMETRY = "tavi-v1.geometry.json"
MAPPING = "tavi-v1.face.json"
GEOMETRY_SHA = "13bd13307d9591ec84a4be75db6bab24e3ba1a256f3d7edc29fccdf0840c1649"
MAPPING_SHA = "8e1fb296e7bb8f96229890e43d98e6fd204a3cf5f2675c45023364a5863420da"


def tavi_assets():
    directory = Path(__file__).parent
    records = []
    for name, digest in ((GEOMETRY, GEOMETRY_SHA), (MAPPING, MAPPING_SHA)):
        data = (directory / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("AVATAR_RIG_CHANGED")
        record = json.loads(data)
        if record["id"] != TAVI:
            raise ValueError("AVATAR_RIG_CHANGED")
        records.append(record)
    return records


def tavi_worker_digest(mira_digest):
    directory = Path(__file__).parent
    pieces = [mira_digest, GEOMETRY_SHA, MAPPING_SHA]
    for name in ("authored_rigs.py", "execute_tavi.py"):
        pieces.append(hashlib.sha256((directory / name).read_bytes()).hexdigest())
    return hashlib.sha256("\n".join(pieces).encode("ascii")).hexdigest()
