"""Opt-in synthetic Shorts recipe through the actual Discovery → S1 → Review boundaries."""
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json

import pytest

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.core.ids import utcnow
from factory.backend.database.models import Artifact, ContentItem, DiscoveryRun, Job, PipelineRun, Source
from factory.backend.discovery import acquisition, original_grant, production, service
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import transcribe, transition
from factory.backend.workers.runner import Worker
from tests.activation_helpers import activation_settings
from tests.loopback_client import TestClient
from tests.asr_helpers import interval, segment, word
from tests.test_discovery import disc, make_profile, rows
from tests.test_discovery_original import mirror, rule
from test_pipeline_prepare import media_settings, tools_or_skip
from test_pipeline_transcribe import StubEngine

# Read this as a test case on existing ports. The public link grants no media rights.
QUERY = "gaming"
CHOICE = "fxVideo0001"
CLIP = {"version": 2, "captions": "PRESET", "min_seconds": 20, "max_seconds": 35, "topic_words": ["игра", "маршрут"]}
LINES = (
    "Почему эта игра допускает два разных пути к финишу?",
    "На карте короткий маршрут проходит через узкий красный мост.",
    "Если спешить, противник перекрывает мост всего одним быстрым ходом.",
    "Проверим другой вариант и сначала пойдём по дальней дороге.",
    "Соперник замечает движение и оставляет проход через центр открытым.",
    "Теперь поворачиваем обратно и спокойно занимаем свободную центральную клетку.",
    "В итоге длинная дорога экономит время благодаря одному повороту.",
)


def fake_speech():
    # Test ASR only. Emit one timed word per half second in a deterministic 32 s tone.
    segments, vad = [], []
    for line, text in enumerate(LINES):
        start = .25 + 4.5 * line
        words = [word(start + n*.5, start + n*.5 + .37, token) for n, token in enumerate(text.split())]
        assert len(words) == 9
        segments.append(segment(line, words))
        vad.append(interval(start, start + 4.37))
    return StubEngine(speech=vad, segments=segments)


def work(engine, settings, job):
    kind = ResourceClass(job["resource_class"])
    assert job["state"] == "QUEUED" and kind in (ResourceClass.CPU, ResourceClass.NET)
    if kind == ResourceClass.NET:
        assert job["stage"] in ("discovery.run", acquisition.STAGE)
    worker = Worker(settings, engine, kind, max_jobs=1, idle_exit_s=0)
    assert worker.run(job_id=job["id"]) == 0
    result, = rows(engine, Job, Job.id == job["id"])
    assert result["state"] == "COMPLETED", (result["stage"], result["state"], result.get("error_code"))
    return result


def test_permitted_short(disc, tmp_path, monkeypatch):
    base, engine, owner, other = disc
    settings = activation_settings(media_settings(base), tmp_path / "test-models").model_copy(
        update={"gpu_enabled": False, "desktop_discovery_only": True})
    tools = tools_or_skip(settings)
    assert settings.youtube_fixture_file and settings.youtube_fixture_file.name == "youtube_discovery.json"
    stub = fake_speech()
    deps = transcribe.Deps(open_engine=lambda spec: stub)
    monkeypatch.setattr(transcribe, "Deps", lambda: deps)
    profile = make_profile(settings, engine, owner, queries=[QUERY])
    scan = service.start_run(engine, settings, owner, profile["id"], actor="ui")
    job, = rows(engine, Job)
    work(engine, settings, job)
    run, = rows(engine, DiscoveryRun)
    assert run["id"] == scan["id"] and run["data_origin"] == "FIXTURE"
    candidates = service.run_detail(engine, settings, owner, scan["id"])["results"]["kept"]
    options = [c["source"]["external_id"] for c in candidates]
    assert len(set(options)) > 1 and CHOICE in options
    source, = rows(engine, Source, Source.external_id == CHOICE)
    assert source["rights_status"] == "UNKNOWN" and source["fetched_at"] and source["refresh_due_at"]
    match, = [m for m in original_grant.choices(engine, settings) if m.external_id == CHOICE]
    media = tmp_path / "own.mp4"
    assert ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
        "testsrc2=size=320x180:rate=30:duration=32", "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=32", "-c:v", "libx264", "-threads", "2",
        "-preset", "ultrafast", "-c:a", "aac", "-shortest", media.name], cwd=tmp_path, timeout=60).ok
    raw = media.read_bytes()
    item = acquisition.Permission(**{**rule(raw, CHOICE), "max_seconds": 33, "review_clip": CLIP})
    path = "/" + item.sha256 + ".mp4"
    trace = []
    with mirror({path: raw}) as (origin, calls):
        for bad, grant in [(replace(match, account=other.id), item),
                           (match, item.model_copy(update={"expires_at": utcnow() - timedelta(seconds=1)}))]:
            with pytest.raises(ValueError):
                original_grant.register(engine, settings, bad, origin, grant)
        assert not calls and not rows(engine, PipelineRun) and not rows(engine, Job, Job.stage == acquisition.STAGE)
        permit = original_grant.register(engine, settings, match, origin, item)
        assert permit.created and not original_grant.register(engine, settings, match, origin, item).created
        for _ in range(25):
            pending = rows(engine, Job, Job.state == "QUEUED")
            # Simulate the supervisor maintenance tick in this in-process worker harness.
            if not pending:
                if transition.reconcile_fanout(engine)["fanned_in"]:
                    continue
                break
            result = work(engine, settings, pending[0])
            trace.append(result["stage"])
        assert calls == [path]
    pipeline, = rows(engine, PipelineRun)
    assert not pipeline["paid_ai_opt_in"] and pipeline["state"] == "COMPLETED", (trace, pipeline["state"])
    artifact, = rows(engine, Artifact, Artifact.id == pipeline["source_artifact_id"])
    origin = artifact["producer"]
    assert artifact["sha256"] == item.sha256 and artifact["rights_class"] == "OWN"
    assert origin["external_id"] == CHOICE and origin["source_id"] == source["id"]
    assert origin["discovery_run_id"] == scan["id"] and origin["use"] == "CLIP_ONLY"
    assert origin["review_clip"] == CLIP and stub.closed and len(stub.main_calls) == 1
    ready, = rows(engine, Job, Job.stage == production.STAGE)
    assert ready["result"].get("clip_id"), (trace, ready["result"])
    clip = ready["result"]["clip_id"]
    item_id = "/api/accounts/gaming/content-items/" + clip
    with TestClient(create_app(settings)) as restored:
        response = restored.get(item_id + "/edit")
        assert response.status_code == 200, response.status_code
        view = response.json()
        assert view["persisted"] and production._eligible(view, item.review_clip)
        master = restored.get(item_id + "/approval-render").json()["approval_render"]
        assert master["state"] == "READY" and master["edit_version_id"] == ready["result"]["edit_id"]
        url = item_id + "/approval-renders/" + master["artifact_id"]
        mp4 = restored.get(url)
        assert mp4.is_success and sha256(mp4.content).hexdigest() == mp4.headers["etag"].strip('"')
        assert restored.get(url.replace("/gaming/", "/food/")).status_code == 404
        captions = restored.get(item_id + "/edit/versions/" + master["edit_version_id"] + "/captions.srt")
        assert captions.is_success, captions.text
        assert all(term in captions.text.lower() for term in CLIP["topic_words"])
    assert all(c["current_review_decision_id"] is None for c in rows(engine, ContentItem))
    (tmp_path / "review.mp4").write_bytes(mp4.content)
    (tmp_path / "review.srt").write_bytes(captions.content)
    print(json.dumps({"query": QUERY, "fixture": True, "asr": "STUB", "candidates": options,
                      "selected": CHOICE, "fetched_at": source["fetched_at"].isoformat(), "scan": scan["id"],
                      "sha256": item.sha256, "rule": CLIP, "jobs": trace, "range": view["range"],
                      "clip": clip, "version": master["edit_version_id"], "master": master["artifact_id"],
                      "master_sha256": sha256(mp4.content).hexdigest(), "captions": sha256(captions.content).hexdigest(),
                      "approval": None, "external_usd": 0}))
