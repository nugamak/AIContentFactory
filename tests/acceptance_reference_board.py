"""Small offline reference board through the existing library and frozen ShotPlan."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import struct
from time import perf_counter
from uuid import uuid4
import wave
import zlib

import pytest
from sqlalchemy import func, select

from factory.backend.creative.models import CreativeReference
from test_creative_library import ROOT, OTHER, UI, character, plan, studio
from test_social_daily import ok

np = pytest.importorskip("numpy")
ROLES = ("front", "prop", "environment", "style", "style")
LABELS = ("traveller", "parcel", "studio", "side light", "matte")
COLORS = ((231, 82, 61), (39, 114, 226), (154, 197, 194), (245, 212, 131), (125, 102, 171))
SCENE = "Studio"
ACTION = "A coral ball travels right toward a blue box. Camera tracks the ball."


def swatch(index, *, shift=0, tint=None):
    """Owned geometric controls. No library images or model calls."""
    y, x = np.indices((320, 320))
    dx, dy = x - 160 - shift, y - 160
    masks = (dx * dx + dy * dy <= 104 ** 2, (abs(dx) < 105) & (abs(dy) < 101),
             y > 172, x + y < 320, (x // 40) % 2 == 0)
    pixels = np.full((320, 320, 3), 246, dtype=np.uint8)
    pixels[masks[index]] = tint or COLORS[index]
    return pixels


def png(data):
    def chunk(tag, b):
        return struct.pack(">I", len(b)) + tag + b + struct.pack(">I", zlib.crc32(tag + b))
    rows = b"".join(b"\0" + row.tobytes() for row in data)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 320, 320, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def features(data):
    # Small rectangular block means. Similar shape alone cannot choose the identity.
    blocks = data.reshape(8, 40, 10, 32, 3).mean(axis=(1, 3, 4))
    bits = (np.diff(blocks, axis=1) > 0).ravel()
    palette = Counter(map(tuple, data[::8, ::8].reshape(-1, 3).tolist())).most_common(2)
    return bits, sorted(col for col, _ in palette)


def click_track(bpm):
    rate = 16000
    samples = np.zeros(5 * rate, dtype="<i2")
    if bpm:
        t = np.arange(480) / rate
        pulse = np.sin(2 * np.pi * 880 * t) * 9500 * np.hanning(len(t))
        for i in range(4000, len(samples) - len(t), round(rate * 60 / bpm)):
            samples[i:i+len(t)] = pulse
    output = BytesIO()
    with wave.open(output, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", "PCM"))
        w.writeframes(samples.tobytes())
    return output.getvalue()


def rhythm(data):
    with wave.open(BytesIO(data), "rb") as w:
        assert (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (16000, 2, 1)
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float)
    rms = np.sqrt((samples.reshape(-1, 160) ** 2).mean(axis=1))
    active = rms > 1000
    ms = np.flatnonzero(active & ~np.r_[False, active[:-1]]) * 10
    gaps = np.diff(ms)
    if len(gaps) < 4 or np.ptp(gaps) > 20:
        return None, []
    return round(60000 / np.median(gaps), 1), ms.tolist()


def freeze(api):
    refs, images = [], {}
    for i, (role, label) in enumerate(zip(ROLES, LABELS, strict=True)):
        source = swatch(i)
        raw = png(source)
        path = ROOT + "/references?media=image&rights=OWN"
        digest = sha256(raw).hexdigest()
        for _ in range(2):
            assert ok(api.post(path, headers=UI, content=raw))["digest"] == digest
        refs.append(dict(role=role, media="image", digest=digest, rights="OWN", evidence="Owned geometric fixture"))
        images[digest] = (raw, label, features(source)[1])
    actor, doc = character(api, references=refs, traits={})
    key = str(uuid4())
    packet = plan(actor)
    packet.update(profile="structured_previs", resolution="480p", ratio="1:1",
                  goal="A coral ball and a blue box")
    for shot, selected in zip(packet["shots"], [[refs[0]], refs, [refs[1]]], strict=True):
        shot.update(scene_id=str(uuid4()), scene=SCENE, camera="camera.static",
                    bindings=[f"{actor}:{r['role']}:{r['digest']}" for r in selected])
    packet["shots"][1].update(action=ACTION)
    packet["shots"][1]["camera"] = "camera.cam_side_track"
    frozen = ok(api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=packet))
    return key, actor, doc, frozen, images


def test_reference_board(studio, tmp_path):
    api, engine = studio
    key, actor, doc, frozen, images = freeze(api)
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(CreativeReference)) == 5
    record = frozen["payload"]["document"]
    assert [len(s["references"]) for s in record["shots"]] == [1, 5, 1]
    assert api.get(OTHER + "/documents/plan/" + key).status_code == 404
    foreign = api.put(f"{OTHER}/characters/{uuid4()}?expected=0", headers=UI, json=doc)
    assert foreign.status_code in (404, 422)
    raw = record["plan"]
    wrong = {**raw, "shots": [dict(s) for s in raw["shots"]]}
    wrong["shots"][1]["bindings"] = [f"{actor}:prop:" + "f" * 64]
    assert api.post(ROOT + "/preview", headers=UI, json=wrong).status_code == 422
    ok(api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**doc, "references": []}))
    assert ok(api.get(f"{ROOT}/documents/plan/{key}?version=1")) == frozen
    linked = record["shots"][1]["references"]
    assert all(r["character_version"] == 1 and r["digest"] in images and r["rights"] == "OWN" for r in linked)
    assert [images[r["digest"]][1] for r in linked if r["role"] == "prop"] == ["parcel"]
    bits, palette = features(swatch(0))
    near, similar = features(swatch(0, shift=2))
    other, different = features(swatch(0, tint=COLORS[1]))
    assert np.array_equal(bits, other) and palette != different
    distance = int(np.count_nonzero(bits != near))
    assert distance <= 8 and palette == similar
    beat, ticks = rhythm(click_track(120))
    assert beat == 120 and max(abs(t - (250 + i*500)) for i, t in enumerate(ticks)) <= 10
    assert len(ticks) == 10 and rhythm(click_track(0)) == (None, [])
    assert abs(rhythm(click_track(96))[0] - 96) < 1
    vectors = np.random.default_rng(42).standard_normal((1024, 256)).astype("float32")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    t = perf_counter()
    hits = [int(np.argmax(vectors @ vectors[i])) for i in range(10)]
    assert hits == list(range(10))
    metrics = dict(search_ms=round((perf_counter()-t)*1000, 2), bytes=vectors.nbytes, exact_records=len(images),
                   roles=[len(s["references"]) for s in record["shots"]], shape_distance=distance,
                   wrong_tint_distance=int(np.count_nonzero(bits != other)), bpm=beat, ticks=ticks,
                   bpm_slow=rhythm(click_track(96))[0], plan=frozen["payload"]["sha256"])
    (tmp_path / "board.json").write_text(json.dumps(metrics), encoding="utf-8")
    print(metrics)
