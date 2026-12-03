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


def test_blending_preserves_rest_and_single_frame_bilabial_closure(exporter):
    times, mixed, interpolation = exporter.speech_keyframes(list("XBACDX"), True)
    assert interpolation == "LINEAR"
    assert times == pytest.approx([0, .5/24, 1.5/24, 2.5/24, 3.5/24, 4.5/24, 5.5/24, 6/24])
    assert list(mixed[1]) == list(mixed[-2]) == [0]*6
    assert list(mixed[3]) == [1, 0, 0, 0, 0, 0]
    assert list(mixed[4]) == [.25, 0, .5, .25, 0, 0]
    assert all(0 <= sum(row) <= 1 for row in mixed)
    step_times, step_poses, step_mode = exporter.speech_keyframes(list("XAA"), False)
    assert step_mode == "STEP" and step_times == pytest.approx([0, 1/24, 3/24])
    assert step_poses == [[0]*6, [1, 0, 0, 0, 0, 0], [0]*6]


def test_makehuman_proxy_binding_scales_offsets_on_each_axis(exporter):
    from makehuman_mouth import fit
    np = exporter.np
    coords = np.array([[0, 0, 0], [4, 6, 8], [2, 1, 0]])
    scales = np.array([[0, 1, 2], [1, 0, 2], [0, 1, 2]])
    direct = fit(coords, np.array([[2]]), None, None, scales)
    assert direct.tolist() == [[2, 1, 0]]
    weighted = fit(coords, np.array([[0, 1, 2]]), np.array([[.25, .25, .5]]),
                   np.array([[1., 2., -1.]]), scales)
    assert weighted.tolist() == [[4, 8, -2]]


def test_oral_inputs_match_the_pack_and_include_the_makehuman_notices(exporter):
    from makehuman_mouth import FILES, read_asset
    for name in FILES:
        raw = read_asset(name)
        if name.endswith((".obj", ".mhclo")):
            assert b"explicitly released as CC0" in raw
            assert b"Jonas Hauquier" in raw
        else:
            assert raw.startswith(b"\x89PNG\r\n\x1a\n")


def test_lower_jaw_motion_leaves_the_upper_teeth_stationary(exporter):
    from makehuman_mouth import oral_geometry, read_asset
    np = exporter.np
    # The pinned lower-teeth and upper-teeth helper ranges in hm08 are consecutive.
    base = np.zeros((15128, 3))
    base[14993, 1] = 1
    jaw = np.zeros_like(base)
    jaw[14992:15060, 1] = -.12
    _, _, _, _, (motion,) = oral_geometry("teeth_base", base, [jaw], exporter.ORIGIN)
    proxy = np.loadtxt(read_asset("teeth_base.mhclo").decode().split("\nverts 0\n")[1].splitlines())
    upper = np.all(proxy[:, :3] >= 15060, axis=1)
    assert upper.sum() == 1984
    assert not motion[upper].any()
    assert motion[~upper, 1] == pytest.approx(-.012, abs=1e-6)
