"""Run explicitly with FACTORY_BEACON_CLIP pointing to the rendered five-second fixture."""
import math
import os
import subprocess
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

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


def check_occlusion(encoder, movie):
    # Centers and colors are independent observations from the authored poses and palette.
    rear, front, chassis = (108, 157, 196), (242, 157, 69), (46, 103, 111)
    rest = [(65, 212, rear), (247, 212, front)]
    back = [(158, 209, chassis), (247, 212, front)]
    both = [(158, 209, front), (154, 209, front)]
    forward = [(65, 212, rear), (154, 209, front)]
    poses = [rest, back, back, both, both, forward, forward, rest]
    frames = [offset+n for offset in (0, 120, 240) for n in (0, 17, 34, 51, 68, 85, 102, 119)]
    select = "+".join(f"eq(n,{n})" for n in frames)
    pixels = subprocess.check_output([encoder, "-v", "error", "-i", movie, "-vf", f"select='{select}',scale=320:320",
                                      "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    assert len(pixels) == 320*320*3*len(frames)
    for i, pose in enumerate(poses*3):
        for x, y, color in pose:
            offset = 3*((i*320+y)*320+x)
            assert math.dist(pixels[offset:offset+3], color) < 35, (frames[i], x, y)


def test_beacon_action_cut_replays_and_honors_withdrawal(migrated, tmp_path, record_testsuite_property):
    settings = media_settings(migrated)
    bins = tools_or_skip(settings)
    encoder = encoding_binary(bins.ffmpeg, "ffmpeg")
    assert encoder
    raw = Path(os.environ["FACTORY_BEACON_CLIP"]).read_bytes()
    digest = sha256(raw).hexdigest()
    engine = make_engine(settings.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, settings.configs_dir)
    with TestClient(create_app(settings)) as api:
        upload = api.post(ROOT+"/references?media=video&rights=OWN", headers=UI, content=raw)
        assert upload.status_code == 200 and upload.json()["digest"] == digest, upload.text
        ref = {"role": "action", "media": "video", "digest": digest, "duration_s": 5, "rights": "OWN",
               "evidence": "Original Factory Beacon geometry, art and gesture sequence"}
        actor, payload = character(api, references=[ref])
        draft = plan(actor)
        draft.update(profile="structured_previs", resolution="480p", ratio="1:1")
        for shot in draft["shots"]:
            shot.update(action="Beacon crosses its arms", bindings=[f"{actor}:action:{digest}"])
        sheet = str(uuid4())
        save = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft)
        assert save.status_code == 200, save.text
        configure(api, "gaming", sheet)
        entry = prepare(api, "gaming")["id"]
        packet = production_packet(engine, "gaming", entry)
        cut = create_cut(settings, engine, "gaming", packet, [digest]*3, tmp_path/"first")
        assert cut["duration_s"] == 15 and cut["fps"] == 24
        assert [(f["sha256"], f["character_id"], f["rights"]) for f in cut["frames"]] == [(digest, actor, "OWN")]*3
        movie = tmp_path/"first"/"cut"/cut["output"]
        assert sha256(movie.read_bytes()).hexdigest() == cut["sha256"]
        check_occlusion(encoder, movie)
    engine.dispose()
    engine = make_engine(settings.db_url)
    with TestClient(create_app(settings)) as api:
        assert api.get(f"{OTHER}/documents/character/{actor}").status_code == 404
        assert production_packet(engine, "gaming", entry) == packet
        assert create_cut(settings, engine, "gaming", packet, [digest]*3, tmp_path/"replay") == cut
        withdrawn = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references": []})
        assert withdrawn.status_code == 200, withdrawn.text
        with pytest.raises(ReviewError, match="CUT_REFERENCE_PERMISSION_REQUIRED"):
            create_cut(settings, engine, "gaming", packet, [digest]*3, tmp_path/"withdrawn")
    engine.dispose()
    assert not (tmp_path/"withdrawn").exists()
    record_testsuite_property("beacon_reference_sha256", digest)
    record_testsuite_property("beacon_cut_sha256", cut["sha256"])
