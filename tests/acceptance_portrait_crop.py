"""Exercise an authored Beacon front portrait through the Creative Library reference-cut path."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import pytest

from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.creative.reference_cut import create_cut
from factory.backend.database.base import make_engine
from factory.backend.review.service import ReviewError
from factory.backend.services.social_daily import production_packet
from test_creative_library import OTHER, ROOT, UI, character, plan, studio
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import configure, prepare


def test_owned_front_image_reaches_the_cut(studio, migrated, tmp_path, record_testsuite_property):
    api, engine = studio
    settings = media_settings(migrated)
    ffmpeg = encoding_binary(tools_or_skip(settings).ffmpeg, "ffmpeg")
    folder = Path(os.environ["FACTORY_BEACON_FRONT_CROP"])
    raw = (folder / "portrait.png").read_bytes()
    receipt = json.loads((folder / "receipt.json").read_bytes())
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == receipt["crop_sha256"]
    upload = api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=raw)
    assert upload.status_code == 200 and upload.json()["digest"] == digest
    actor, payload = character(api, name="Beacon", references=[{
        "role": "front", "media": "image", "rights": "OWN", "digest": digest,
        "evidence": "Original Factory drawing and authored five-point crop",
    }])
    draft = plan(actor)
    draft.update(profile="structured_previs", resolution="480p", ratio="1:1")
    for shot in draft["shots"]:
        shot["bindings"] = [f"{actor}:front:{digest}"]
    sheet = str(uuid4())
    save = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft)
    assert save.status_code == 200, save.text
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")["id"]
    packet = production_packet(engine, "gaming", entry)
    choices = [digest] * 3
    cut = create_cut(settings, engine, "gaming", packet, choices, tmp_path / "first")
    assert cut["duration_s"] == 15 and cut["fps"] == 24
    assert [(f["sha256"], f["character_id"], f["rights"]) for f in cut["frames"]] == [(digest, actor, "OWN")] * 3
    output = tmp_path / "first" / "cut" / cut["output"]
    assert cut["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    pixels = subprocess.check_output(
        [ffmpeg, "-v", "error", "-i", output, "-an", "-vf",
         "select='eq(n,0)+eq(n,119)+eq(n,120)+eq(n,239)+eq(n,240)+eq(n,359)',scale=256:256",
         "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45,
    )
    assert len(pixels) == 6 * 256 * 256 * 3
    for frame in range(6):
        for x, y in receipt["crop_points"][:2]:
            offset = 3 * (frame * 256 * 256 + round(y + 4) * 256 + round(x))
            assert math.dist(pixels[offset:offset + 3], (132, 217, 207)) < 30
    assert api.get(f"{OTHER}/documents/character/{actor}").status_code == 404
    reopened = make_engine(settings.db_url)
    try:
        assert production_packet(reopened, "gaming", entry) == packet
        assert create_cut(settings, reopened, "gaming", packet, choices, tmp_path / "replay") == cut
        withdrawn = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references": []})
        assert withdrawn.status_code == 200
        with pytest.raises(ReviewError, match="CUT_REFERENCE_PERMISSION_REQUIRED"):
            create_cut(settings, reopened, "gaming", packet, choices, tmp_path / "withdrawn")
        assert not (tmp_path / "withdrawn").exists()
    finally:
        reopened.dispose()
    record_testsuite_property("front_image_sha256", digest)
    record_testsuite_property("rendered_cut_sha256", cut["sha256"])
