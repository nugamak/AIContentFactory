from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.database.models import Artifact, ContentItem, ReviewDecision
from factory.backend.jobs.states import ResourceClass
from factory.backend.review import master, render
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, studio
from test_creative_reference_cut import story
from test_daily_assembly import request_for
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import ok


def test_whole_cut_approval_and_revoked_source(story, migrated):
    _, engine, _, _, actor, character = story
    assembly, body = request_for(story)
    settings = media_settings(migrated)
    tools_or_skip(settings)
    with TestClient(create_app(settings)) as api:
        job = ok(api.post(assembly, headers=UI, json=body))["job_id"]
        def runner():
            return Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run()
        assert runner() == 0
        receipt = ok(api.get(assembly + "/receipt", params={"job_id": job}))
        handoff = {"job_id": job, "sha256": receipt["sha256"], "audio_intent": "INTENTIONAL_SILENCE",
                   "rights_confirmed": True}
        assert api.post(assembly + "/review", headers=UI, json={**handoff, "rights_confirmed": False}).status_code == 422
        assert api.post(assembly.replace("/gaming/", "/food/") + "/review", headers=UI, json=handoff).status_code == 404
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: ok(api.post(assembly + "/review", headers=UI, json=handoff)), range(2)))
        link = results[0]
        assert results == [link, link]
        path = "/api/accounts/gaming/content-items/" + link["item_id"]
        edit = ok(api.get(path + "/edit"))
        assert edit["words"] == [] and edit["range"]["duration_us"] == 15_000_000
        assert "first_word" not in edit["range"]
        with engine.connect() as conn:
            item = conn.execute(select(ContentItem.__table__).where(ContentItem.id == link["item_id"])).mappings().one()
            assert item["pool_candidate_id"] is None and item["transcript_artifact_id"] is None
            assert item["suggestion_qa_state"] == "NOT_RUN"
        request = {"edit_version_id": link["edit_version_id"]}
        render_path = path + "/approval-render"
        first = ok(api.post(render_path, headers=UI, json=request))
        assert first == ok(api.post(render_path, headers=UI, json=request))
        assert runner() == 0
        status = ok(api.get(render_path))
        assert status["approval_render"]["state"] == "READY", status
        master_id = status["approval_render"]["artifact_id"]
        decision = {**request, "decision": "APPROVED", "expected_item_version": status["item_version"],
                    "subject_artifact_id": master_id}
        assert ok(api.post(path + "/review", headers=UI, json=decision))["item"]["review_state"] == "APPROVED"
        assert ok(api.post(path + "/review", headers=UI, json=decision))["replayed"]
        with engine.connect() as conn:
            approval = conn.execute(select(ReviewDecision.subject_artifact_sha256, Artifact.sha256, Artifact.media_info)
                .join(Artifact, Artifact.id == ReviewDecision.subject_artifact_id)
                .where(ReviewDecision.content_item_id == link["item_id"])).one()
            assert approval[0] == approval[1]
            assert approval[2]["qa"]["audio_intent"] == "INTENTIONAL_SILENCE"
        assert ok(api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI,
                          json={**character, "references": []}))["version"] == 2
        revoked = api.post(path + "/review", headers=UI, json=decision)
        assert revoked.status_code == 409 and revoked.json()["detail"]["code"] == "CUT_REFERENCE_PERMISSION_REQUIRED"


def test_qa_distinguishes_silence_audible_and_absent_stream(migrated, tmp_path):
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    rt = master.runtime(tools)
    assert rt is not None
    engine = None  # The QA routine only probes and decodes files.
    ctx = SimpleNamespace(lease=SimpleNamespace(job_id="qa", token="0"*8, attempt=1),
                          settings=settings, engine=engine, cancel=None, check_cancelled=lambda: None)
    attempt = render._Attempt(ctx, render.Deps())
    attempt.runtime = rt
    clips: dict[str, Path] = {}
    for kind, audio in [
        ("silent", ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]),
        ("audible", ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]),
        ("missing", []),
    ]:
        target = tmp_path / (kind + ".mp4")
        generated = ffmpeg.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
            "color=c=red:s=1080x1920:r=30", *audio, "-t", "1", "-threads", "2", "-c:v", "libx264",
            "-vf", master.TAG, "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-colorspace", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", str(target)])
        assert generated.ok, generated.stderr
        clips[kind] = target
    params = {"qa_identity": "test"}
    for kind, intent in (("silent", "INTENTIONAL_SILENCE"), ("audible", "AUDIBLE")):
        checked = attempt._checked(rt, clips[kind], params, 1_000_000, audio_intent=intent)
        assert checked["qa"]["metrics"]["audio_samples"] > 0
        assert checked["qa"]["result"] == "PASS"
    for kind, intent, code in [("silent", None, "SILENT_AUDIO"), ("silent", "AUDIBLE", "SILENT_AUDIO"),
                               ("audible", "INTENTIONAL_SILENCE", "AUDIO_INTENT_MISMATCH"),
                               ("missing", "INTENTIONAL_SILENCE", "AUDIO_STREAM_MISSING"),
                               ("missing", "AUDIBLE", "AUDIO_STREAM_MISSING")]:
        with pytest.raises(master.MasterFailed, match=code):
            attempt._checked(rt, clips[kind], params, 1_000_000, audio_intent=intent)
