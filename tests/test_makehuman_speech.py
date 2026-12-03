"""Asset and timing boundaries for the optional authored portrait exporter."""
import hashlib
import importlib
from pathlib import Path

import pytest


@pytest.fixture
def exporter(monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools/pose-motion/fixtures"))
    return importlib.import_module("makehuman_speech")


def test_asset_pin_matches_exact_bytes_including_line_endings(exporter, tmp_path):
    path = tmp_path / "mesh.obj"
    raw = b"v 1 2 3\n"
    path.write_bytes(raw)
    pin = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    assert exporter.pinned_text(path, pin) == ["v 1 2 3"]
    path.write_bytes(raw.replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError, match="pinned"):
        exporter.pinned_text(path, pin)


def test_gltf_binary_layout_aligns_animation_and_index_buffers(exporter):
    buf = exporter.GltfBuffer()
    indices = buf.add([0, 1, 2], "SCALAR", indices=True)
    times = buf.add([0, 1/24], "SCALAR", bounds=True)
    assert buf.views[indices] == {"buffer": 0, "byteOffset": 0, "byteLength": 6, "target": 34963}
    assert buf.views[times] == {"buffer": 0, "byteOffset": 8, "byteLength": 8}
    assert buf.accessors[times]["count"] == 2 and buf.accessors[times]["max"][0] == pytest.approx(1/24)
