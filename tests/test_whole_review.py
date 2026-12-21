from concurrent.futures import ThreadPoolExecutor
import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.core.ids import utcnow
from factory.backend.database.models import Artifact, ContentItem, Job, ReviewDecision
from factory.backend.jobs import social_journal
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import master, render
from factory.backend.services import social_hub, social_providers
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, studio
from test_creative_reference_cut import story
from test_daily_assembly import request_for
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import ok


@pytest.mark.parametrize("legacy_master", [False, True])
def test_whole_cut_approval_and_revoked_source(story, migrated, monkeypatch, legacy_master):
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
        with monkeypatch.context() as previous:
            if legacy_master:
                # Produce this master with the pre-CFR identity and encoder argv.
                original_args = master.render_args
                previous.setattr(master, "caption_identity", lambda payload: {})
                previous.setattr(master, "render_args", lambda *a, **kw: original_args(*a, **{**kw, "whole_cfr": False}))
            first = ok(api.post(render_path, headers=UI, json=request))
            assert first == ok(api.post(render_path, headers=UI, json=request))
            assert runner() == 0
        status = ok(api.get(render_path))
        assert status["approval_render"]["state"] == "READY", status
        master_id = status["approval_render"]["artifact_id"]
        assert ok(api.post(render_path, headers=UI, json=request))["approval_render"]["artifact_id"] == master_id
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
        _check_mock_publication(api, engine, settings, assembly, path, link, master_id, approval[0], monkeypatch)
        assert ok(api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI,
                          json={**character, "references": []}))["version"] == 2
        revoked = api.post(path + "/review", headers=UI, json=decision)
        assert revoked.status_code == 409 and revoked.json()["detail"]["code"] == "CUT_REFERENCE_PERMISSION_REQUIRED"

    # An approved composition cannot be represented in 0021. Refuse before
    # either Review table is rebuilt, even after the source grant was revoked.
    from alembic import command
    from factory.backend.database.migrate import alembic_config, current_revision

    with pytest.raises(RuntimeError, match="containing whole compositions"):
        command.downgrade(alembic_config(settings.db_url), "0021")
    assert current_revision(settings.db_url) == "0022"
    with engine.connect() as conn:
        assert conn.scalar(select(ContentItem.current_edit_version_id).where(
            ContentItem.id == link["item_id"])) == link["edit_version_id"]
        assert conn.scalar(select(ReviewDecision.subject_artifact_sha256).where(
            ReviewDecision.content_item_id == link["item_id"])) == approval[0]
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def _check_mock_publication(api, engine, settings, assembly, path, link, master_id, digest, monkeypatch):
    social = "/api/accounts/gaming/social"
    hub = ok(api.get(social))
    choice, = [candidate for candidate in hub["masters"] if candidate["artifact_id"] == master_id]
    binding = {key: choice[key] for key in ("item_id", "edit_id", "artifact_id", "sha256", "rights_version", "decision_id")}
    assert binding["sha256"] == digest and binding["edit_id"] == link["edit_version_id"]
    live = api.post(path + "/publication-readiness", headers=UI,
                    json={"edit_version_id": binding["edit_id"], "artifact_id": master_id})
    assert live.status_code == 409 and live.json()["detail"]["code"] == "WHOLE_PUBLICATION_UNAVAILABLE"
    api_path = social + "/connections"
    destination = ok(api.put(api_path, headers=UI, json={"platform": "X", "external_id": "301",
                     "label": "Offline fixture", "scopes": social_providers.CATALOG["X"]["required_scopes"]}))
    # These requests exercise approval and handoff using one due slot, even across a wall-clock minute boundary.
    slot = utcnow()
    with monkeypatch.context() as clock:
        clock.setattr(social_hub, "utcnow", lambda: slot)
        plan = {"request_id": str(uuid4()), "master": binding, "timezone": hub["timezone"],
                "local_time": slot.astimezone(ZoneInfo(hub["timezone"])).strftime("%Y-%m-%dT%H:%M"),
                "targets": [{"connection_id": destination["id"], "version": destination["version"], "text": "Test cut"}]}
        refused = api.post(social + "/plans", headers=UI, json=plan)
        assert refused.json()["detail"]["code"] == "DAILY_MASTER_HANDOFF_REQUIRED"
        assert ok(api.post(assembly.removesuffix("/assembly") + "/bind-master", headers=UI, json=binding))["master"] == binding
        wrong = {**plan, "master": {**binding, "sha256": "0"*64}}
        assert api.post(social + "/plans", headers=UI, json=wrong).json()["detail"]["code"] == "SOCIAL_APPROVAL_OR_RIGHTS_CHANGED"
        scheduled = ok(api.post(social + "/plans", headers=UI, json=plan))
        assert ok(api.post(social + "/plans", headers=UI, json=plan)) == scheduled
    job_id, = scheduled["jobs"]
    with engine.connect() as conn:
        job = conn.execute(select(Job.__table__).where(Job.stage == social_journal.STAGE)).mappings().one()
        rel_path = conn.scalar(select(Artifact.rel_path).where(Artifact.id == master_id))
        assert job["id"] == job_id and job["state"] == "QUEUED"
        assert all(job["payload"][key] == value for key, value in binding.items())
        assert job["payload"]["mode"] == "MOCK"
    queued, = ok(api.get(social))["jobs"]
    assert queued["master"] == {"edit_id": binding["edit_id"], "artifact_id": master_id, "sha256": digest}
    video = MediaPaths(settings.media_dir).resolve_rel(job["account_id"], rel_path)
    original = video.read_bytes()
    assert sha256(original).hexdigest() == digest
    try:
        video.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        failed = ok(api.post(social + f"/jobs/{job_id}/simulate", headers=UI, json={}))
        assert failed["state"] == "FAILED" and failed["error"] == "RENDER_UNAVAILABLE"
        assert all(event["kind"] not in ("SUBMITTING", "CONFIRMED") for event in failed["events"])
    finally:
        video.write_bytes(original)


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


def test_whole_master_keeps_one_frame_per_tick_across_colour_tag_changes(migrated, tmp_path):
    tools = tools_or_skip(media_settings(migrated))

    def encode(*args):
        result = ffmpeg.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", *args], cwd=tmp_path)
        assert result.ok, result.stderr

    for name, colour, tags in [("tagged", "red", ["-colorspace", "bt709"]), ("untagged", "blue", [])]:
        encode("-f", "lavfi", "-i", f"color=c={colour}:s=144x256:r=24:d=1", "-threads", "1",
               "-c:v", "libx264", *tags, f"{name}.mp4")
    (tmp_path / "list.txt").write_text("file tagged.mp4\nfile untagged.mp4\n", encoding="ascii")
    encode("-f", "concat", "-i", "list.txt", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-t", "2", "source.mp4")
    out = tmp_path / "master.mp4"
    args = master.render_args(tmp_path / "source.mp4", out, start_us=0, end_us=2_000_000, framing_policy="CENTER",
                              video_index=0, audio_index=1, color=master.SourceColor("bt709", "limited", {}),
                              whole_cfr=True)
    encoded = ffmpeg.run(tools.ffmpeg, args)
    assert encoded.ok, encoded.stderr
    probe = ffmpeg.run(tools.ffprobe, ["-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=avg_frame_rate,nb_frames,duration", "-of", "json", str(out)])
    assert json.loads(probe.stdout)["streams"][0] == {
        "avg_frame_rate": "30/1", "nb_frames": "60", "duration": "2.000000"}
