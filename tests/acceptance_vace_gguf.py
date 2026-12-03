"""Run after generating an actual VACE scene and a narrated 15-second Beacon take."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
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


@pytest.mark.skipif("FACTORY_VACE_GGUF_STORE" not in os.environ, reason="separately provisioned GPU trial")
def test_account_scoped_gguf_generation(studio, migrated, tmp_path, record_testsuite_property):
    api, engine = studio
    front = Path(os.environ["FACTORY_BEACON_FRONT_CROP"]) / "portrait.png"
    raw = front.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    reply = api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=raw)
    assert reply.status_code == 200 and reply.json()["digest"] == digest
    actor, payload = character(api, name="Beacon", traits={"iris_pattern": "Two circular cyan lights"},
                               references=[{"digest": digest, "role": "front", "media": "image", "rights": "OWN",
                                            "evidence": "Original Factory drawing of Beacon."}])
    draft = plan(actor)
    draft.update(profile="structured_previs", resolution="480p", ratio="1:1",
                 goal="Move smoothly closer to the same teal robot in the reference image.")
    for shot in draft["shots"]:
        shot.update(scene="Dark teal studio", action="The camera moves closer to the teal robot's cream faceplate and orange antenna.",
                    bindings=[f"{actor}:front:{digest}"])
    sheet = str(uuid4())
    saved = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft)
    assert saved.status_code == 200, saved.text
    configure(api, "gaming", sheet, topics=["An original two-dimensional robot in a quiet teal studio"])
    entry = prepare(api, "gaming")["id"]
    packet = production_packet(engine, "gaming", entry)
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(packet), encoding="utf-8")
    grant = "Local generative conditioning trial with the original Factory Beacon artwork."
    command = [sys.executable, "-m", "factory.backend.creative.vace_pilot", "--account", "gaming",
               "--packet", str(packet_path), "--shot", "1", "--reference", digest, "--conditioning-evidence", grant,
               "--seed", "27", "--model-layout", "gguf", "--push-in", "--runtime-python", os.environ["FACTORY_VACE_RUNTIME"],
               "--model-dir", os.environ["FACTORY_VACE_GGUF_STORE"], "--out"]
    env = {**os.environ, "FACTORY_DATA_DIR": str(migrated.data_dir), "FACTORY_CONFIGS_DIR": str(migrated.configs_dir)}
    out = tmp_path / "generated"
    result = subprocess.run(command + [str(out)], env=env, capture_output=True, text=True, timeout=1860)
    assert result.returncode == 0, result.stderr
    receipt = json.loads((out / "shot/receipt.json").read_bytes())
    assert receipt["packet_sha256"] == packet["packet_sha256"] and receipt["reference_sha256"] == digest
    assert receipt["conditioning_permission_sha256"] == hashlib.sha256(grant.encode()).hexdigest()
    assert receipt["runtime"]["model_layout"] == "vace-1.3b-gguf-q4k"
    assert receipt["model_layout"] == receipt["runtime"]["model_layout"]
    assert len({item["repo"] for item in receipt["model_sources"]}) == 3
    assert receipt["runtime"]["conditioning"] == "push-in-guided-frames"
    assert receipt["sha256"] == hashlib.sha256((out / "shot/pilot.mp4").read_bytes()).hexdigest()
    assert receipt["approval"] is None and (receipt["frames"], receipt["fps"], receipt["dimensions"]) == (17, 8, [256, 256])
    assert api.get(f"{OTHER}/documents/character/{actor}").status_code == 404
    withdrawn = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references": []})
    assert withdrawn.status_code == 200
    denied = subprocess.run(command + [str(tmp_path / "withdrawn")], env=env, capture_output=True, text=True, timeout=30)
    assert denied.returncode != 0 and "VACE_PINNED_FICTIONAL_IMAGE_REQUIRED" in denied.stderr
    assert not (tmp_path / "withdrawn").exists()
    record_testsuite_property("account_scoped_shot_sha256", receipt["sha256"])


def test_generated_cutaway_reaches_the_reviewable_media(studio, migrated, tmp_path, record_testsuite_property):
    api, engine = studio
    settings = media_settings(migrated)
    ffmpeg = encoding_binary(tools_or_skip(settings).ffmpeg, "ffmpeg")
    scene = Path(os.environ["FACTORY_VACE_SHOT"])
    receipt = json.loads((scene / "receipt.json").read_bytes())
    product_shot = receipt.get("schema") == "factory.vace-pilot.v1"
    authored = receipt.get("schema") == "factory.beacon-authored-tilt.v1"
    movie = scene / ("pilot.mp4" if product_shot else "scene.mp4")
    if authored and "speech" in receipt:
        assert receipt["fps"] == 24 and receipt["frames"] in (120, 360)
    else:
        assert receipt["fps"] == 8 and receipt["frames"] in (17, 41, 121)
    generated_seconds = min(15, receipt["frames"] // receipt["fps"])
    start = 15 - generated_seconds

    def upload(path, media, rights):
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        response = api.post(f"{ROOT}/references?media={media}&rights={rights}", headers=UI, content=raw)
        assert response.status_code == 200 and response.json()["digest"] == digest
        return digest

    image_digest = upload(Path(os.environ["FACTORY_BEACON_FRONT_CROP"]) / "portrait.png", "image", "OWN")
    assert receipt["reference_sha256"] == image_digest
    rights = "OWN" if authored else "LICENSED"
    generated = upload(movie, "video", rights)
    assert receipt["sha256" if product_shot else "mp4_sha256"] == generated
    original = upload(Path(os.environ["FACTORY_BEACON_ALIGNED_CLIP"]), "video", "LICENSED")
    narration = upload(Path(os.environ["FACTORY_BEACON_NARRATION"]), "audio", "LICENSED")
    if authored and "speech" in receipt:
        assert receipt["speech"]["wav_sha256"] == narration
    references = [
        {"role": "front", "media": "image", "rights": "OWN", "digest": image_digest, "evidence": "Original Beacon portrait."},
        {"role": "motion", "media": "video", "rights": "LICENSED", "digest": original, "duration_s": 15,
         "evidence": "Original Beacon gesture with licensed isolated Piper timing."},
        {"role": "action", "media": "video", "rights": rights, "digest": generated, "duration_s": receipt["frames"] / receipt["fps"],
         "evidence": ("Factory original Beacon artwork and authored head motion." if authored else
                      "Local VACE qualification using the original front portrait and pinned model manifest.")},
    ]
    actor, payload = character(api, name="Beacon", references=references)
    draft = plan(actor)
    draft.update(profile="structured_previs", resolution="480p", ratio="1:1", language="ru")
    sequence = ([(start, "motion", original)] if start else []) + [(generated_seconds, "action", generated)]
    draft["shots"] = [dict(draft["shots"][0], duration=duration, bindings=[f"{actor}:{role}:{digest}"])
                      for duration, role, digest in sequence]
    sheet = str(uuid4())
    saved = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft)
    assert saved.status_code == 200, saved.text
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")["id"]
    packet = production_packet(engine, "gaming", entry)
    grant = (narration, "LICENSED", "Denis RU voice under the owner's isolated listening approval")
    choices = [digest for _, _, digest in sequence]
    cut = create_cut(settings, engine, "gaming", packet, choices, tmp_path / "first", narration_grant=grant)
    output = tmp_path / "first" / "cut" / cut["output"]
    assert hashlib.sha256(output.read_bytes()).hexdigest() == cut["sha256"]
    expected_shots = ([(original, 0, start)] if start else []) + [(generated, start, 15)]
    assert [(row["sha256"], row["start_s"], row["end_s"]) for row in cut["frames"]] == expected_shots
    assert cut["approval"] is None and cut["narration"]["sha256"] == narration

    def decode(path, start):
        return subprocess.check_output(
            [ffmpeg, "-v", "error", "-ss", str(start), "-i", path, "-an", "-vf", "fps=24,scale=256:256",
             "-frames:v", str(generated_seconds * 24), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45,
        )

    expected, actual = decode(movie, 0), decode(output, start)
    frame_size = 256 * 256 * 3
    assert len(expected) == len(actual) == generated_seconds * 24 * frame_size
    errors = [sum(abs(a-b) for a,b in zip(expected[i:i+frame_size], actual[i:i+frame_size])) / frame_size
              for i in range(0, len(actual), frame_size)]
    assert max(errors) < 6
    assert api.get(f"{OTHER}/documents/character/{actor}").status_code == 404
    reopened = make_engine(settings.db_url)
    try:
        assert production_packet(reopened, "gaming", entry) == packet
        assert create_cut(settings, reopened, "gaming", packet, choices, tmp_path / "replay", narration_grant=grant) == cut
        withdrew = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references": references[:2]})
        assert withdrew.status_code == 200
        with pytest.raises(ReviewError, match="CUT_REFERENCE_PERMISSION_REQUIRED"):
            create_cut(settings, reopened, "gaming", packet, choices, tmp_path / "withdrawn", narration_grant=grant)
        assert not (tmp_path / "withdrawn").exists()
    finally:
        reopened.dispose()
    record_testsuite_property("vace_reference_sha256", generated)
    record_testsuite_property("master_sha256", cut["sha256"])
    record_testsuite_property("max_cutaway_frame_rgb_mae", max(errors))
