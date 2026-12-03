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


def test_short_contacts_keep_a_display_frame_and_the_legacy_track(exporter, tmp_path):
    import json
    import wave
    from piper_cues import read_track

    wav = tmp_path / "voice.wav"
    with wave.open(str(wav), "wb") as out:
        out.setparams((1, 2, 2400, 0, "NONE", "not compressed"))
        out.writeframes(bytes(800))
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    timing = tmp_path / "timing.json"
    # Each frame contains 100 samples. Both short contacts start after a frame boundary.
    timing.write_text(json.dumps({"version": 1, "voice": "test", "wav_sha256": digest,
        "sample_rate": 2400, "sample_count": 400,
        "phonemes": [["a", 115], ["f", 70], ["a", 31], ["ð", 50], ["a", 34], ["v", 100]]}))
    expected = {"legacy": "DDDB", "ff": "DGDG", "ff-th": "DGHG"}
    for mode, track in expected.items():
        shapes, _ = read_track(timing, wav, digest, 4, phone_shapes=exporter.PHONE_SHAPES[mode])
        assert "".join(shapes) == track
    for code, (name, blob) in exporter.CONSONANTS.items():
        directory = Path(exporter.__file__).parent / "assets/makehuman-visemes"
        assert exporter.pinned_text(directory / f"viseme_{name}.target", blob)
        codes = {**exporter.TARGETS, code: (name, blob)}
        _, weights, _ = exporter.speech_keyframes(["X", code, "A"], True, codes)
        assert weights[2][-1] == .5
        assert weights[3][0] == 1


def test_oral_inputs_match_the_pack_and_include_the_makehuman_notices(exporter):
    from makehuman_mouth import FILES, read_asset
    for name in FILES:
        raw = read_asset(name)
        if name.endswith((".obj", ".mhclo")):
            assert b"explicitly released as CC0" in raw
            assert b"Jonas Hauquier" in raw
        else:
            assert raw.startswith(b"\x89PNG\r\n\x1a\n")


def test_th_adjustment_tapers_from_tip_and_preserves_left_right_symmetry(exporter):
    from makehuman_mouth import interdental_tip
    np = exporter.np
    points = np.array([[0, 0, .04], [0, 0, .031], [0, 0, .012], [.018, 0, .04],
                       [-.009, 0, .04], [.009, 0, .04]])
    motion = interdental_tip(points)
    assert motion[0] == pytest.approx([0, .007, .021])
    assert 0 < motion[1, 2] < motion[0, 2]
    assert not motion[2:4].any()
    assert motion[4] == pytest.approx(motion[5])
    assert not motion[:, 0].any()


def test_coronal_profiles_assign_dd_and_nn_on_the_native_clock(exporter, tmp_path):
    import json
    import wave
    from piper_cues import read_track

    wav = tmp_path / "contacts.wav"
    with wave.open(str(wav), "wb") as out:
        out.setparams((1, 2, 2400, 0, "NONE", "not compressed"))
        out.writeframes(bytes(1200))
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    phones = ["ð", "d", "n", "t", "f", "m"]
    timing = tmp_path / "contacts.json"
    timing.write_text(json.dumps({"version": 1, "voice": "test", "wav_sha256": digest,
        "sample_rate": 2400, "sample_count": 600, "phonemes": [[p, 100] for p in phones]}))
    for mode, track in [("ff-th", "HBBBGA"), ("ff-th-dd", "HIBIGA"), ("ff-th-dd-nn", "HIJIGA")]:
        sampled, _ = read_track(timing, wav, digest, 6, phone_shapes=exporter.PHONE_SHAPES[mode])
        assert "".join(sampled) == track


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
