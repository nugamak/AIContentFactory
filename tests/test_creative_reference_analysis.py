from uuid import uuid4

import pytest

from factory.backend.core import ffmpeg
from factory.backend.core.ids import sha256_hex
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker

from acceptance_reference_video_draft import _read_ordinal, _record_control
from test_creative_library import ROOT, UI, character, studio
from test_pipeline_prepare import tools_or_skip

ANALYSES = ROOT + "/reference-analyses"
OTHER = ANALYSES.replace("gaming", "food")


@pytest.mark.parametrize("variable", [False, True])
def test_reference_analysis_through_saved_shotplan(studio, migrated, tmp_path, variable):
    api, engine = studio
    installed = tools_or_skip(migrated)
    encoder = ffmpeg.encoding_binary(installed.ffmpeg, "ffmpeg")
    assert encoder
    actor, _ = character(api)
    video = tmp_path / "Локальный референс.mp4"
    _record_control(video, encoder, variable)
    media = video.read_bytes()
    upload = api.post(ROOT + "/references?media=video&rights=OWN", content=media, headers=UI)
    assert upload.status_code == 200
    options = {"digest": upload.json()["digest"], "rights": "OWN", "evidence": "Owned control fixture"}
    assert api.post(OTHER, json=options, headers=UI).status_code == 404
    started = api.post(ANALYSES, json=options, headers=UI)
    assert started.status_code == 200, started.text
    job = started.json()["job_id"]
    assert started.json()["state"] == "QUEUED"
    assert api.post(ANALYSES, json=options, headers=UI).json()["job_id"] == job
    assert api.get(ANALYSES + "?job_id=" + job).json()["analysis"] is None

    assert Worker(migrated, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    state = api.get(ANALYSES + "?job_id=" + job).json()
    assert state["state"] == "COMPLETED", state
    assert api.get(ANALYSES).json() == state
    measured = state["analysis"]
    assert measured["source_sha256"] == sha256_hex(media)
    assert measured["rights_evidence_sha256"] == sha256_hex(options["evidence"].encode())
    assert measured["suggested_cuts"] == [27, 58, 87]
    assert measured["decoded_frame_count"] == 120
    assert not measured["has_audio"]
    assert api.get(OTHER + "?job_id=" + job).status_code == 404
    assert api.get(f"{OTHER}/{job}/frames/27").status_code == 404
    assert api.get(f"{ANALYSES}/{job}/frames/999").status_code == 404
    for frame in measured["frames"]:
        ordinal = frame["ordinal"]
        expected_ticks = (ordinal + (ordinal // 30 * 4 if variable else 0)) * 1001
        assert frame["source_pts"] == expected_ticks
        response = api.get(f"{ANALYSES}/{job}/frames/{ordinal}")
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "private, no-store"
        assert sha256_hex(response.content) == frame["sha256"]
        image = tmp_path / "Кадр.jpg"
        image.write_bytes(response.content)
        assert _read_ordinal(encoder, image) == ordinal

    draft = {"sha256": measured["sha256"], "character": {"id": actor, "version": 1},
             "language": "ru" if variable else "en", "cuts": [28, 58, 87]}
    path = f"{ANALYSES}/{job}/draft"
    assert api.post(f"{OTHER}/{job}/draft", json=draft, headers=UI).status_code == 404
    assert api.post(path, json={**draft, "sha256": "0"*64}, headers=UI).status_code == 409
    for invalid in ([2], [58, 28], [58, 58], [120]):
        assert api.post(path, json={**draft, "cuts": invalid}, headers=UI).status_code == 422
    response = api.post(path, json=draft, headers=UI)
    assert response.status_code == 200, response.text
    plan = response.json()
    ranges = [s["reference_source"] for s in plan["shots"]]
    assert [(s["start_frame"], s["end_frame_exclusive"]) for s in ranges] == [(0,28),(28,58),(58,87),(87,120)]
    assert ranges[0]["end_us"] == ranges[1]["start_us"] == 1_167_833
    assert not any(d["kind"] == "plan" for d in api.get(ROOT).json()["documents"])
    plan_id = str(uuid4())
    plan["shots"][1]["action"] = "Open the comparison panel"
    save = api.put(f"{ROOT}/plans/{plan_id}?expected=0", json=plan, headers=UI)
    assert save.status_code == 200, save.text
    assert api.get(f"{ROOT}/documents/plan/{plan_id}?version=1").json() == save.json()
    assert save.json()["payload"]["document"]["plan"]["shots"][1]["reference_source"] == ranges[1]
    assert measured["source_sha256"] not in save.json()["payload"]["document"]["shots"][1]["prompt"]
    plan["shots"][1]["reference_source"]["start_us"] += 1
    rejected = api.put(f"{ROOT}/plans/{plan_id}?expected=1", json=plan, headers=UI)
    assert rejected.json()["detail"]["code"] == "REFERENCE_MEASUREMENT_CHANGED"


def test_corrupt_reference_cannot_yield_images_or_a_draft(studio, migrated):
    api, engine = studio
    tools_or_skip(migrated)
    tags_only = b"\x00\x00\x00\x0cftypisom"
    saved = api.post(ROOT + "/references?media=video&rights=OWN", content=tags_only, headers=UI).json()
    started = api.post(ANALYSES, json={"digest": saved["digest"], "rights": "OWN", "evidence": "Invalid fixture"},
                       headers=UI).json()
    assert Worker(migrated, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    job = started["job_id"]
    status = api.get(ANALYSES + "?job_id=" + job).json()
    assert status["state"] == "FAILED"
    assert status["error_code"] == "REFERENCE_DECODE_FAILED" and not status["analysis"]
    assert api.get(f"{ANALYSES}/{job}/frames/0").status_code == 409
