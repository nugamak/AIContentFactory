"""Use the owned Beacon portrait, gesture and voice to verify a real CPU camera move."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import api_daily, configure, ok, prepare


def prepare_camera_story(api):
    def upload(path, kind, right):
        blob = path.read_bytes()
        digest = sha256(blob).hexdigest()
        result = ok(api.post(f"{ROOT}/references?media={kind}&rights={right}", headers=UI, content=blob))
        assert result["digest"] == digest
        return digest

    image = upload(Path(os.environ["FACTORY_BEACON_FRONT_CROP"]) / "portrait.png", "image", "OWN")
    gesture = upload(Path(os.environ["FACTORY_BEACON_ALIGNED_CLIP"]), "video", "LICENSED")
    voice = upload(Path(os.environ["FACTORY_BEACON_NARRATION"]), "audio", "LICENSED")
    refs = [
        {"role":"front", "media":"image", "rights":"OWN", "digest":image, "evidence":"Factory-authored Beacon portrait."},
        {"role":"motion", "media":"video", "rights":"LICENSED", "digest":gesture, "duration_s":15,
         "evidence":"Owner-authorized local edit of the timed Beacon gesture."},
    ]
    actor, payload = character(api, name="Beacon", references=refs)
    draft = plan(actor)
    draft.update(profile="structured_previs", resolution="480p", ratio="1:1", language="ru")
    draft["shots"] = [dict(draft["shots"][0], duration=duration, bindings=[f"{actor}:{role}:{digest}"])
                      for duration, role, digest in [(13, "motion", gesture), (2, "front", image)]]
    sheet = str(uuid4())
    ok(api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft))
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")["id"]
    route = api_daily("gaming") + f"/entries/{entry}/assembly"
    options = ok(api.get(route + "-options"))
    body = {"choices":[gesture, image], "confirmed":True, "packet_sha256":options["packet_sha256"],
            "narration":{"digest":voice, "rights":"LICENSED", "evidence":"Denis isolated local listening trial."}}
    return route, body, actor, payload, refs


def test_cpu_worker_renders_the_selected_portrait_move(studio, migrated, tmp_path, record_testsuite_property):
    api, engine = studio
    settings = media_settings(migrated)
    encoder = encoding_binary(tools_or_skip(settings).ffmpeg, "ffmpeg")
    route, body, actor, payload, refs = prepare_camera_story(api)
    invalid = api.post(route, json={**body, "push_in_shots":[1]}, headers=UI)
    assert invalid.json()["detail"]["code"] == "CUT_PUSH_IN_REQUIRES_SELECTED_STILL"
    body["push_in_shots"] = [2]
    job = ok(api.post(route, json=body, headers=UI))["job_id"]
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    params = {"job_id":job}
    with TestClient(create_app(settings)) as restarted:
        receipt = ok(restarted.get(route + "/receipt", params=params))
        assert receipt == ok(restarted.post(route, json=body, headers=UI))["receipt"]
        response = restarted.get(route + "/video", params=params)
        assert response.status_code == 200 and sha256(response.content).hexdigest() == receipt["sha256"]
        assert [f.get("camera_effect") for f in receipt["frames"]] == [None, "push_in_2d"]
        assert receipt["model"] is None and receipt["narration"]["sha256"] == body["narration"]["digest"]
        movie = tmp_path / "camera-cut.mp4"
        movie.write_bytes(response.content)
        (tmp_path / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        denied = restarted.get(route.replace("/gaming/", "/food/") + "/video", params=params)
        assert denied.status_code == 404
        ok(api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references":refs[1:]}))
        assert restarted.get(route + "/video", params=params).json()["detail"]["code"] == "CUT_REFERENCE_PERMISSION_REQUIRED"

    pixels = subprocess.check_output([encoder, "-v", "error", "-ss", "13", "-i", movie, "-an", "-vf", "scale=256:256",
                                      "-frames:v", "48", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    frame_bytes = 256 * 256 * 3
    assert len(pixels) == 48 * frame_bytes
    def eye_x(frame, start):
        hits = []
        for y in range(115, 156):
            for x in range(start, start + 54):
                offset = 3 * (256 * y + x)
                red, green, blue = frame[offset:offset+3]
                if green > 160 and blue > 150 and green + blue > 2 * red + 55 and abs(green - blue) < 65:
                    hits.append(x)
        assert len(hits) > 30
        return sum(hits) / len(hits)
    spacing = []
    for i in range(0, len(pixels), frame_bytes):
        frame = pixels[i:i+frame_bytes]
        spacing.append(eye_x(frame, 143) - eye_x(frame, 59))
    assert 73 < spacing[0] < 77 and 92 < spacing[-1] < 96
    assert all(after >= before - 1.2 for before, after in zip(spacing, spacing[1:]))
    record_testsuite_property("master_sha256", receipt["sha256"])
    record_testsuite_property("eye_spacing_endpoints", [round(spacing[0], 2), round(spacing[-1], 2)])
