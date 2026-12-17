"""No live credentials, requests or real people. Synthetic HTTP, real queue and FFmpeg."""
import hashlib
import os
from pathlib import Path
import subprocess

import httpx
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select
from test_creative_library import UI, studio
from test_creative_reference_cut import story
from test_daily_assembly import ok, request_for
from test_pipeline_prepare import media_settings, tools_or_skip
from test_replicate_result import DONE, ID, MODEL, offline

from factory.backend.api.app import create_app
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.creative import replicate_result
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue, JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker


def request(story):
    api, engine, packet, *_ = story
    root, _ = request_for(story)
    shot = ok(api.get(root + "-options"))["shots"][0]
    lookup = {"packet_sha256": packet["packet_sha256"], "scene_id": shot["scene_id"]}
    body = {**lookup, "prediction": ID, "model": MODEL, "direction_sha256": shot["direction_sha256"],
            "rights": "LICENSED", "evidence": "Local test pattern", "confirmed": True}
    return api, engine, root, shot, lookup, body


@pytest.mark.skipif(os.name != "nt", reason="Windows working directory limit")
def test_long_unicode_and_network_path_fail_before_provider(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("No credential lookup before path validation")
    monkeypatch.setattr(replicate_result, "read_credential", forbidden)
    with pytest.raises(replicate_result.ResultError, match="SHORTER_PATH"):
        replicate_result.fetch(ID, MODEL, tmp_path / ("🎥" * 115) / "дубль 1.mp4", tmp_path)
    with pytest.raises(replicate_result.ResultError, match="NEW_MP4_PATH"):
        replicate_result.fetch(ID, MODEL, Path("//example.invalid/share/take.mp4"), tmp_path)


def test_exact_limit_with_real_mp4_in_unicode_path(migrated, tmp_path, monkeypatch):
    tools = tools_or_skip(migrated)
    source = tmp_path / "source.mp4"
    subprocess.run([encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=128x96:rate=24:duration=1", "-c:v", "libx264", "-threads", "1",
                    str(source)], check=True, timeout=30)
    pad = replicate_result.MAX_TAKE - source.stat().st_size
    data = source.read_bytes() + pad.to_bytes(4, "big") + b"free" + bytes(pad - 8)
    calls = offline(monkeypatch, httpx.Response(200, json={**DONE, "input": {"prompt": "кадр"}}),
                    httpx.Response(200, content=data))
    out = tmp_path / "Данные проекта" / "дубль один.mp4"
    out.parent.mkdir()
    receipt = replicate_result.fetch(ID, MODEL, out, tools.ffprobe,
                                     expected_prompt_sha256=hashlib.sha256("кадр".encode()).hexdigest())
    assert len(calls) == 2 and out.read_bytes() == data and receipt["size_bytes"] == 4194304


def test_reopen_pending_then_attach_and_render(story, migrated, tmp_path, monkeypatch):
    api, engine, root, shot, lookup, body = request(story)
    url = root + "/prediction"
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    path = tmp_path / "Дубль с пробелами.mp4"
    subprocess.run([encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=128x96:rate=24:duration=6", "-c:v", "libx264", "-threads", "1",
                    str(path)], check=True, timeout=30)
    assert api.post(url, headers=UI, json={**body, "confirmed": False}).status_code == 422
    assert api.post(url, headers=UI, json={**body, "direction_sha256": "a"*64}).status_code == 409
    assert api.get(url.replace("/gaming/", "/food/"), params=lookup).status_code == 404
    first = ok(api.post(url, headers=UI, json=body))
    assert first == ok(api.post(url, headers=UI, json=body))
    other = ok(api.get(root + "-options"))["shots"][1]
    assert api.post(url, headers=UI, json={**body, "scene_id": other["scene_id"],
                    "direction_sha256": other["direction_sha256"]}).status_code == 409
    def run(*replies):
        with monkeypatch.context() as patch:
            calls = offline(patch, *replies)
            assert Worker(settings, engine, ResourceClass.NET, max_jobs=1, idle_exit_s=0).run() == 0
            assert len(calls) == len(replies)
    run(httpx.Response(200, json={**DONE, "status": "processing"}))
    with TestClient(create_app(settings)) as new:
        pending = ok(new.get(url, params=lookup))["observation"]
        assert pending["phase"] == "PENDING" and not pending["take_sha256"]
        retry = {**body, "previous": pending["job_id"]}
        second = ok(new.post(url, headers=UI, json=retry))
        assert second["observation"]["job_id"] != pending["job_id"]
        assert new.post(url, headers=UI, json=body).status_code == 409
        inputs = {"prompt": shot["prompt"], "seed": 12}
        run(httpx.Response(200, json={**DONE, "input": inputs}), httpx.Response(200, content=path.read_bytes()))
        saved = ok(new.get(url, params=lookup))["observation"]
        assert saved["phase"] == "ATTACHED" and saved["state"] == "COMPLETED", saved
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert saved["take_sha256"] == digest
        queue = ok(new.get("/api/queue/jobs", params={"job_id": saved["job_id"]}))
        assert digest not in str(queue) and body["evidence"] not in str(queue)
        assert ok(new.post(url, headers=UI, json=retry))["observation"] == saved
        with engine.connect() as conn:
            data = conn.scalar(select(CreativeVersion.payload).where(CreativeVersion.kind == "returned_take"))
            assert data["digest"] == digest and data["provider_job_id"] == ID and data["model"] == MODEL
            assert data["prompt_sha256"] == hashlib.sha256(shot["prompt"].encode()).hexdigest()
            assert len(data["input_sha256"]) == 64
        _, assembly = request_for(story)
        assembly["choices"] = [digest, *assembly["choices"][1:]]
        job = ok(new.post(root, headers=UI, json=assembly))["job_id"]
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
        receipt = ok(new.get(root + "/receipt", params={"job_id": job}))
        assert receipt["frames"][0]["sha256"] == digest
        assert receipt["frames"][0]["grant_sha256"]
        ok(new.post(root + "/review", headers=UI, json={"job_id": job, "sha256": receipt["sha256"],
                  "audio_intent": "INTENTIONAL_SILENCE", "rights_confirmed": True}))


def test_discovery_session_cannot_enqueue_or_claim_a_saved_prediction(story, migrated):
    api, engine, root, shot, lookup, body = request(story)
    url = root + "/prediction"
    restricted = migrated.model_copy(update={"desktop_discovery_only": True, "net_workers": 1})
    with TestClient(create_app(restricted)) as local:
        assert ok(local.get(url, params=lookup))["discovery_only"]
        assert local.post(url, headers=UI, json=body).status_code == 409
        assert ok(local.get(url, params=lookup))["observation"] is None
        saved = ok(api.post(url, headers=UI, json=body))["observation"]["job_id"]
        assert ok(local.get(url, params=lookup))["observation"]["job_id"] == saved

    calls = []

    def record(ctx):
        calls.append(ctx.lease.stage)
        return {}

    queue = JobQueue(engine)
    allowed = ("discovery.run", "discovery.original")
    for i, stage in enumerate(allowed):
        queue.enqueue(JobSpec(stage, ResourceClass.NET, {}, priority=-1 - i))
    handlers = {stage: record for stage in (*allowed, "creative.daily.replicate")}

    def run(settings, job_id=None):
        worker = Worker(settings, engine, ResourceClass.NET, max_jobs=3, idle_exit_s=0, handlers=handlers)
        assert worker.run(job_id=job_id) == 0

    run(restricted, saved)
    run(restricted)
    assert calls == list(allowed)
    assert queue.get(saved)["attempts"] == 0
    run(migrated, saved)
    assert calls[-1] == "creative.daily.replicate" and queue.get(saved)["attempts"] == 1


@pytest.mark.parametrize("failure", ["prompt", "size"])
def test_worker_rejects_mismatch_and_oversize(story, migrated, monkeypatch, failure):
    api, engine, root, shot, lookup, body = request(story)
    url = root + "/prediction"
    job = ok(api.post(url, headers=UI, json=body))["observation"]["job_id"]
    settings = media_settings(migrated)
    tools_or_skip(settings)
    prompt = shot["prompt"] if failure == "size" else "wrong"
    calls = offline(monkeypatch, httpx.Response(200, json={**DONE, "input": {"prompt": prompt}}),
                    httpx.Response(200, headers={"content-length": str(4*1024*1024+1)}, content=b"x"))
    Worker(settings, engine, ResourceClass.NET, max_jobs=1, idle_exit_s=0).run()
    assert len(calls) == (2 if failure == "size" else 1)
    with engine.connect() as conn:
        assert not conn.scalar(select(CreativeVersion.digest).where(CreativeVersion.kind == "returned_take"))
        error = conn.scalar(select(Job.last_error).where(Job.id == job))
    view = ok(api.get(url, params=lookup))["observation"]
    assert view["reason"] == ("RESULT_SIZE_INVALID" if failure == "size" else "PREDICTION_PROMPT_MISMATCH"), error


def test_replicate_session_is_explicit_and_never_consumes_search_or_other_net_jobs(
    story, migrated, tmp_path, monkeypatch,
):
    from factory import desktop
    from factory.backend.workers.supervisor import worker_env

    monkeypatch.setenv("FACTORY_DESKTOP_REPLICATE_ONLY", "true")
    monkeypatch.setenv("FACTORY_DESKTOP_DISCOVERY_ONLY", "true")
    for args in ([], ["--discovery"], ["--local-gpu"]):
        assert not desktop.session_settings(tmp_path, args).desktop_replicate_only
    with pytest.raises(ValueError):
        desktop.session_settings(tmp_path, ["--replicate", "--discovery"])
    session = desktop.session_settings(tmp_path, ["--replicate"])
    assert session.desktop_replicate_only and not session.desktop_discovery_only
    assert session.net_workers == session.cpu_workers == 1
    assert not (session.pub_workers or session.ai_workers or session.gpu_enabled or session.socpublic_enabled)
    assert worker_env(session)["FACTORY_DESKTOP_REPLICATE_ONLY"] == "true"

    api, engine, root, shot, lookup, body = request(story)
    queue = JobQueue(engine)
    others = ("discovery.run", "discovery.original", "future.net")
    for stage in others:
        queue.enqueue(JobSpec(stage, ResourceClass.NET, {}, priority=100))
    saved = ok(api.post(root + "/prediction", headers=UI, json=body))["observation"]["job_id"]
    calls = []

    def record(ctx):
        calls.append(ctx.lease.stage)
        return {}

    def run(discovery=False, target=None):
        settings = migrated.model_copy(update={"desktop_replicate_only": True, "desktop_discovery_only": discovery})
        handlers = {stage: record for stage in (*others, "creative.daily.replicate")}
        worker = Worker(settings, engine, ResourceClass.NET, max_jobs=4, idle_exit_s=0, handlers=handlers)
        assert worker.run(job_id=target) == 0

    run(discovery=True)
    with engine.connect() as conn:
        original = conn.scalar(select(Job.id).where(Job.stage == "discovery.original"))
    assert original
    run(target=original)
    assert not calls and queue.get(saved)["attempts"] == 0
    run()
    assert calls == ["creative.daily.replicate"]
    assert queue.get(saved)["attempts"] == 1 and queue.get(original)["attempts"] == 0
