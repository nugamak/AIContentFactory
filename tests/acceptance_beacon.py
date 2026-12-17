"""Run explicitly with FACTORY_BEACON_CLIP pointing to the rendered five-second fixture."""
import math
import os
import subprocess
from array import array
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.creative.reference_cut import create_cut
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.review.service import ReviewError
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.social_daily import production_packet
from test_creative_library import OTHER, ROOT, UI, character, plan
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import configure, prepare


def check_occlusion(encoder, movie, dynamic=False, single_take=False):
    # Centers and colors are independent observations from the authored poses and palette.
    rear, front, chassis = (108, 157, 196), (242, 157, 69), (46, 103, 111)
    rest = [(65, 212, rear), (247, 212, front)]
    back = [(158, 209, chassis), (247, 212, front)]
    both = [(158, 209, front), (154, 209, front)]
    forward = [(65, 212, rear), (154, 209, front)]
    visible = [(158, 209, rear), (247, 212, front)] if dynamic else back
    blue_on_top = [(158, 209, rear), (154, 209, rear)] if dynamic else both
    # The hand stays still while the depth changes. The two adjacent frames must disagree.
    sample_frames = (0, 17, 33, 34, 51, 67, 68, 85, 102, 119)
    poses = [rest, back, back, visible, both, both, blue_on_top, forward, forward, rest]
    if single_take:
        frames = [0, 51, 102, 103, 154, 205, 206, 256, 308, 359]
    else:
        frames = [offset+n for offset in (0, 120, 240) for n in sample_frames]
        poses *= 3
    select = "+".join(f"eq(n,{n})" for n in frames)
    pixels = subprocess.check_output([encoder, "-v", "error", "-i", movie, "-vf", f"select='{select}',scale=320:320",
                                      "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    assert len(pixels) == 320*320*3*len(frames)
    for i, pose in enumerate(poses):
        for x, y, color in pose:
            offset = 3*((i*320+y)*320+x)
            assert math.dist(pixels[offset:offset+3], color) < 35, (frames[i], x, y)


def verify_narrated_cut(encoder, source, narration, cut):
    def mouth_dimensions(path):
        rgb = subprocess.check_output([encoder, "-v", "error", "-i", path, "-an", "-vf",
                                       "scale=320:320,crop=32:10:140:128", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        frame_bytes = 32*10*3
        assert len(rgb) == 360*frame_bytes
        sizes = []
        for offset in range(0, len(rgb), frame_bytes):
            frame = rgb[offset:offset+frame_bytes]
            mask = []
            for i in range(0, frame_bytes, 3):
                pixel = frame[i:i+3]
                # Attribute anti-aliased edges to the nearer of the two authored chin colors.
                if math.dist(pixel, (24, 50, 59)) < math.dist(pixel, (246, 224, 172)):
                    mask.append(i//3)
            assert mask
            xs = [i % 32 for i in mask]
            sizes.append((max(xs)-min(xs)+1, mask[-1]//32-mask[0]//32+1))
        return sizes

    def pcm(path):
        raw = subprocess.check_output([encoder, "-v", "error", "-i", path, "-vn", "-ac", "1",
                                       "-ar", "16000", "-t", "15", "-c:a", "pcm_s16le", "-f", "s16le", "-"])
        samples = array("h")
        samples.frombytes(raw)
        return samples

    original, edited = mouth_dimensions(source), mouth_dimensions(cut)
    mouth_error = max(abs(a-b) for before, after in zip(original, edited) for a,b in zip(before, after))
    heights = [height for _, height in edited]
    assert max(heights)-min(heights) >= 2 and mouth_error <= 1
    expected, actual = pcm(narration), pcm(cut)
    assert len(actual) == 15*16000 and 0 < len(expected) <= len(actual)
    actual = actual[:len(expected)]
    similarity = sum(a*b for a, b in zip(expected, actual)) / math.sqrt(
        sum(a*a for a in expected) * sum(b*b for b in actual))
    assert similarity > 0.99
    return mouth_error, similarity


@pytest.mark.parametrize("take", ["fixed", "changing-depth", "narrated", "phonetic", "aligned"])
def test_beacon_action_cut_replays_and_honors_withdrawal(migrated, tmp_path, record_testsuite_property, take):
    settings = media_settings(migrated)
    bins = tools_or_skip(settings)
    encoder = encoding_binary(bins.ffmpeg, "ffmpeg")
    assert encoder
    variable = {"fixed": "FACTORY_BEACON_CLIP", "changing-depth": "FACTORY_BEACON_DEPTH_CLIP",
                "narrated": "FACTORY_BEACON_MARK_CLIP", "phonetic": "FACTORY_BEACON_PHONETIC_CLIP",
                "aligned": "FACTORY_BEACON_ALIGNED_CLIP"}[take]
    if take != "fixed" and variable not in os.environ:
        pytest.skip(f"Set {variable} to the rendered {take} fixture")
    source = Path(os.environ[variable])
    raw = source.read_bytes()
    narrated = take in ("narrated", "phonetic", "aligned")
    rights = "LICENSED" if narrated else "OWN"
    evidence = "Original Factory Beacon artwork and motion"
    if take == "narrated":
        evidence = "Factory Beacon art, NVIDIA Mark Open Model License, approved Denis narration trial"
    if take == "phonetic":
        evidence = "Factory Beacon art, Rhubarb phonetic cues, approved Denis narration trial"
    if take == "aligned":
        evidence = "Factory Beacon art, native phoneme timings from approved Denis narration trial"
    digest = sha256(raw).hexdigest()
    engine = make_engine(settings.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, settings.configs_dir)
    with TestClient(create_app(settings)) as api:
        upload = api.post(f"{ROOT}/references?media=video&rights={rights}", headers=UI, content=raw)
        assert upload.status_code == 200 and upload.json()["digest"] == digest, upload.text
        ref = {"role": "action", "media": "video", "digest": digest, "duration_s": 15 if narrated else 5,
               "rights": rights, "evidence": evidence}
        actor, payload = character(api, name="Beacon", references=[ref])
        draft = plan(actor)
        draft.update(profile="structured_previs", resolution="480p", ratio="1:1")
        grant = None
        if narrated:
            narration = Path(os.environ["FACTORY_BEACON_NARRATION"])
            wav = narration.read_bytes()
            uploaded = api.post(ROOT+"/references?media=audio&rights=LICENSED", headers=UI, content=wav)
            assert uploaded.status_code == 200 and uploaded.json()["digest"] == sha256(wav).hexdigest()
            grant = (uploaded.json()["digest"], "LICENSED", "Denis RU voice under the owner's isolated listening approval")
            draft.update(shots=[dict(draft["shots"][0], duration=15)], language="ru")
        for shot in draft["shots"]:
            shot.update(action="Beacon crosses its arms", bindings=[f"{actor}:action:{digest}"])
        sheet = str(uuid4())
        save = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft)
        assert save.status_code == 200, save.text
        configure(api, "gaming", sheet)
        entry = prepare(api, "gaming")["id"]
        packet = production_packet(engine, "gaming", entry)
        choices = [digest] * len(draft["shots"])
        cut = create_cut(settings, engine, "gaming", packet, choices, tmp_path/"first", narration_grant=grant)
        assert cut["duration_s"] == 15 and cut["fps"] == 24
        assert [(f["sha256"], f["character_id"], f["rights"]) for f in cut["frames"]] == [(digest, actor, rights)]*len(choices)
        movie = tmp_path/"first"/"cut"/cut["output"]
        assert sha256(movie.read_bytes()).hexdigest() == cut["sha256"]
        check_occlusion(encoder, movie, take != "fixed", narrated)
        if narrated:
            assert cut["narration"]["sha256"] == grant[0]
            error, similarity = verify_narrated_cut(encoder, source, narration, movie)
            record_testsuite_property("mouth_max_error_px", error)
            record_testsuite_property("audio_cosine_at_zero_lag", similarity)
    engine.dispose()
    engine = make_engine(settings.db_url)
    with TestClient(create_app(settings)) as api:
        assert api.get(f"{OTHER}/documents/character/{actor}").status_code == 404
        assert production_packet(engine, "gaming", entry) == packet
        assert create_cut(settings, engine, "gaming", packet, choices, tmp_path/"replay", narration_grant=grant) == cut
        withdrawn = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references": []})
        assert withdrawn.status_code == 200, withdrawn.text
        with pytest.raises(ReviewError, match="CUT_REFERENCE_PERMISSION_REQUIRED"):
            create_cut(settings, engine, "gaming", packet, choices, tmp_path/"withdrawn", narration_grant=grant)
    engine.dispose()
    assert not (tmp_path/"withdrawn").exists()
    record_testsuite_property("beacon_reference_sha256", digest)
    record_testsuite_property("beacon_cut_sha256", cut["sha256"])
