"""Exercise the queued Daily assembly with the actual RU or EN authored speech take."""
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_pipeline_prepare import media_settings
from test_social_daily import api_daily, configure, ok, prepare


def prepare_spoken_story(api, take, narration):
    source = json.loads((take / "receipt.json").read_bytes())
    assert (source["frames"], source["fps"]) == (360, 24)
    if source["schema"] == "factory.makehuman-speech.v1":
        name, rights, ratio = "Terracotta", "LICENSED", "9:16"
        evidence = "CC0 MakeHuman hm08 geometry and OVR mouth targets, rendered locally with licensed Piper speech."
        if source.get("mouth_assets"):
            assert source["mouth_assets"] == ["teeth_base", "tongue01"]
            evidence = "CC0 MakeHuman hm08, OVR visemes, teeth_base and tongue01. Licensed local Piper narration."
        voice, audio_digest = source["voice"], source["wav_sha256"]
    else:
        assert source["schema"] == "factory.beacon-authored-tilt.v1"
        name, rights, ratio = "Beacon", "OWN", "1:1"
        evidence = "Original Factory drawing and authored 15-second speaking gesture."
        voice, audio_digest = source["speech"]["alignment"]["voice"], source["speech"]["wav_sha256"]
    language = {"en_US-joe-medium": "en", "ru_RU-denis-medium": "ru"}[voice]
    video_bytes = (take / "scene.mp4").read_bytes()
    clip = hashlib.sha256(video_bytes).hexdigest()
    wav_bytes = narration.read_bytes()
    wav = hashlib.sha256(wav_bytes).hexdigest()
    assert clip == source["mp4_sha256"] and wav == audio_digest
    for kind, grant, digest, data in [("video", rights, clip, video_bytes), ("audio", "LICENSED", wav, wav_bytes)]:
        result = ok(api.post(f"{ROOT}/references?media={kind}&rights={grant}", headers=UI, content=data))
        assert result["digest"] == digest
    actor, payload = character(api, name=name, references=[{
        "role": "action", "media": "video", "rights": rights, "digest": clip, "duration_s": 15,
        "evidence": evidence,
    }])
    draft = plan(actor)
    draft.update(profile="structured_previs", resolution="480p", ratio=ratio, language=language)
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
    take = Path(os.getenv("FACTORY_SPEAKING_TAKE") or os.environ["FACTORY_BEACON_SPEAKING_TAKE"])
    narration = Path(os.getenv("FACTORY_NARRATION") or os.environ["FACTORY_BEACON_NARRATION"])
    route, body, actor, payload = prepare_spoken_story(api, take, narration)
    job = ok(api.post(route, json=body, headers=UI))["job_id"]
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with TestClient(create_app(settings)) as restarted:
        params = {"job_id": job}
        receipt = ok(restarted.get(route + "/receipt", params=params))
        assert receipt.get("reference_video_crf") == settings.reference_cut_video_crf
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
