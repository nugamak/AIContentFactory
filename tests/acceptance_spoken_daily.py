"""Exercise the queued Daily assembly with the actual RU or EN authored speech take."""
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from factory.backend.api.app import create_app
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_pipeline_prepare import media_settings
from test_social_daily import api_daily, configure, ok, prepare


def prepare_spoken_story(api, take, narration):
    source = json.loads((take / "receipt.json").read_bytes())
    assert (source["schema"], source["frames"], source["fps"]) == ("factory.beacon-authored-tilt.v1", 360, 24)
    voice = source["speech"]["alignment"]["voice"]
    language = {"en_US-joe-medium": "en", "ru_RU-denis-medium": "ru"}[voice]
    video_bytes = (take / "scene.mp4").read_bytes()
    clip = hashlib.sha256(video_bytes).hexdigest()
    wav_bytes = narration.read_bytes()
    wav = hashlib.sha256(wav_bytes).hexdigest()
    assert clip == source["mp4_sha256"] and wav == source["speech"]["wav_sha256"]
    for kind, rights, digest, data in [("video", "OWN", clip, video_bytes), ("audio", "LICENSED", wav, wav_bytes)]:
        result = ok(api.post(f"{ROOT}/references?media={kind}&rights={rights}", headers=UI, content=data))
        assert result["digest"] == digest
    actor, payload = character(api, name="Beacon", references=[{
        "role": "action", "media": "video", "rights": "OWN", "digest": clip, "duration_s": 15,
        "evidence": "Original Factory drawing and authored 15-second speaking gesture.",
    }])
    draft = plan(actor)
    draft.update(profile="structured_previs", resolution="480p", ratio="1:1", language=language)
    draft["shots"] = [dict(draft["shots"][0], duration=15, bindings=[f"{actor}:action:{clip}"])]
    sheet = str(uuid4())
    ok(api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft))
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")["id"]
    route = api_daily("gaming") + f"/entries/{entry}/assembly"
    options = ok(api.get(route + "-options"))
    body = {"choices": [clip], "confirmed": True, "packet_sha256": options["packet_sha256"],
            "narration": {"digest": wav, "rights": "LICENSED", "evidence": f"Owner-authorized local {voice} trial."}}
    return route, body, actor, payload


def test_spoken_take_survives_queue_and_restart(studio, migrated, tmp_path):
    api, engine = studio
    settings = media_settings(migrated)
    take = Path(os.environ["FACTORY_BEACON_SPEAKING_TAKE"])
    route, body, actor, payload = prepare_spoken_story(api, take, Path(os.environ["FACTORY_BEACON_NARRATION"]))
    job = ok(api.post(route, json=body, headers=UI))["job_id"]
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with TestClient(create_app(settings)) as restarted:
        params = {"job_id": job}
        receipt = ok(restarted.get(route + "/receipt", params=params))
        assert receipt == ok(restarted.post(route, json=body, headers=UI))["receipt"]
        assert receipt["narration"]["sha256"] == body["narration"]["digest"]
        assert [(f["sha256"], f["start_s"], f["end_s"]) for f in receipt["frames"]] == [(body["choices"][0], 0, 15)]
        response = restarted.get(route + "/video", params=params)
        assert response.status_code == 200 and hashlib.sha256(response.content).hexdigest() == receipt["sha256"]
        (tmp_path / "daily.mp4").write_bytes(response.content)
        (tmp_path / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        denied = restarted.get(route.replace("/gaming/", "/food/") + "/video", params=params)
        assert denied.status_code == 404
        ok(api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references": []}))
        assert restarted.get(route + "/video", params=params).json()["detail"]["code"] == "CUT_REFERENCE_PERMISSION_REQUIRED"
