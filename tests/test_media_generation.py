"""Offline provider transport with real SQLite, worker leases, budgets and FFmpeg."""
from datetime import timedelta
import json
import subprocess

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.ai import budget
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.core.ids import utcnow
from factory.backend.creative import replicate_result
from factory.backend.database.models import AICall, Job
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import media_generation as gen
from factory.backend.workers.runner import Worker
from test_creative_library import UI, studio
from test_creative_reference_cut import cut_story
from test_daily_assembly import ok
from test_daily_prediction import request
from test_pipeline_prepare import media_settings, tools_or_skip
from test_replicate_result import URL


@pytest.fixture
def pilot(studio, migrated, monkeypatch):
    story = cut_story(studio, ratio="9:16")
    api, engine, root, shot, lookup, body = request(story)
    settings = media_settings(migrated)
    tools_or_skip(settings)
    monkeypatch.setattr(api.app.state.settings, "media_generation_enabled", False)
    path = root + "/generation"
    quote = ok(api.get(path, params=lookup))
    assert quote["blocked"] == "SESSION_DISABLED"
    settings.media_generation_enabled = True
    monkeypatch.setattr(api.app.state.settings, "media_generation_enabled", True)
    payload = {k: body[k] for k in ("scene_id", "direction_sha256", "packet_sha256", "evidence", "rights", "confirmed")}
    payload.update(request_sha256=quote["request_sha256"])
    assert api.post(path, headers=UI, json=payload).status_code == 403
    permit = {k: quote[k] for k in ("account_id", "packet_sha256", "model")}
    permit.update(currency="USD", max_micros=50_000, requests=[quote["request_sha256"]],
                  expires_at=(utcnow() + timedelta(hours=1)).isoformat())
    (settings.data_dir / gen.PERMIT).write_text(json.dumps(permit))
    assert ok(api.get(path, params=lookup))["blocked"] == "PAID_AI_DISABLED"
    budget.set_paid_ai(engine, enabled=True, daily_cap_micros=50_000, monthly_cap_micros=50_000,
                       actor="ui", time_zone=gen.BUDGET_TIME_ZONE)
    assert api.post(path, headers=UI, json={**payload, "request_sha256": "0"*64}).status_code == 409
    assert api.post(path, headers=UI, json={**payload, "confirmed": False}).status_code == 422
    assert api.post(path.replace("/gaming/", "/food/"), headers=UI, json=payload).status_code == 404
    job = ok(api.post(path, headers=UI, json=payload))
    assert ok(api.post(path, headers=UI, json=payload)) == job
    assert job["job_id"] and job["reserved_micros"] is None
    monkeypatch.setattr(replicate_result, "read_credential", lambda *_: "test-no-secret")
    return api, engine, settings, path, lookup, payload, job["job_id"]


def run(settings, engine, monkeypatch, handle):
    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kw: httpx.MockTransport(handle))
    assert Worker(settings, engine, ResourceClass.NET, max_jobs=1, idle_exit_s=0).run() == 0


def test_generation_lost_ack_never_posts_again(pilot, monkeypatch):
    api, engine, settings, path, lookup, body, job = pilot
    posted = []

    def lost(req):
        posted.append(req.method)
        with engine.connect() as conn:
            assert conn.scalar(select(AICall.state).where(AICall.job_id == job)) == "SUBMITTING"
        raise httpx.ReadTimeout("do not log credentials")

    run(settings, engine, monkeypatch, lost)
    saved = ok(api.post(path, headers=UI, json=body))
    assert saved["phase"] == "OUTCOME_UNKNOWN" and saved["reserved_micros"] == 50000
    with engine.begin() as conn:
        assert conn.scalar(select(AICall.state).where(AICall.job_id == job)) == "OUTCOME_UNKNOWN"
        conn.execute(update(Job).where(Job.id == job).values(state="QUEUED", next_attempt_at=utcnow()))
    run(settings, engine, monkeypatch, lost)
    assert posted == ["POST"]
    assert ok(api.get(path, params=lookup))["job_id"] == job


def test_generation_revoked_before_lease(pilot, monkeypatch):
    api, engine, settings, path, lookup, body, job = pilot
    (settings.data_dir / gen.PERMIT).unlink()
    run(settings, engine, monkeypatch, lambda req: pytest.fail("No network"))
    assert ok(api.get(path, params=lookup))["state"] == "FAILED"
    with engine.connect() as conn:
        assert not conn.scalar(select(AICall.id).where(AICall.job_id == job))


def test_generation_resumes_by_id_and_attaches_once(pilot, tmp_path, monkeypatch):
    api, engine, settings, path, lookup, body, job = pilot
    tools = tools_or_skip(settings)
    source = tmp_path / "source.mp4"
    subprocess.run([encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                    "color=red:s=480x832:r=16", "-frames:v", "81", "-c:v", "libx264", "-threads", "1",
                    str(source)], check=True, timeout=30)
    sent = []
    record = dict(id="synthetic001", model=gen.PROVIDER.model, status="starting")

    def reply(req):
        sent.append(req.method)
        if str(req.url) == URL:
            assert "authorization" not in req.headers
            return httpx.Response(200, content=source.read_bytes())
        assert req.headers["authorization"] == "Bearer test-no-secret"
        if req.method == "POST":
            assert req.url.path == "/v1/models/wan-video/wan-2.2-t2v-fast/predictions"
            record.update(json.loads(req.content))
            inputs = record["input"]
            assert inputs["num_frames"] == 81 and inputs["frames_per_second"] == 16
            assert inputs.get("interpolate_output", True) is False
            assert inputs["optimize_prompt"] is False
            assert inputs["disable_safety_checker"] is False
            return httpx.Response(201, json=record)
        with engine.connect() as conn:
            meta = conn.scalar(select(AICall.provider_meta).where(AICall.job_id == job))
            assert meta == {"prediction": record["id"]}
        assert req.url.path == "/v1/predictions/synthetic001"
        return httpx.Response(200, json=record)

    run(settings, engine, monkeypatch, reply)
    pending = ok(api.get(path, params=lookup))
    assert pending["prediction"] == record["id"] and pending["phase"] == "POLLING", pending
    record.update(status="succeeded", output=URL)
    with engine.begin() as conn:
        conn.execute(update(Job).where(Job.id == job).values(next_attempt_at=utcnow()))
    run(settings, engine, monkeypatch, reply)
    done = ok(api.post(path, headers=UI, json=body))
    assert sent == ["POST", "GET", "GET", "GET"]
    assert done["digest"] and done["phase"] == "ATTACHED"
    assert done["state"] == "COMPLETED"
    with engine.connect() as conn:
        call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
        assert call.state == "SUCCESS" and call.actual_cost_micros is None
        assert call.output_sha256 == done["digest"]
        assert call.estimated_cost_micros == 50_000
    assert done["digest"] not in str(ok(api.get("/api/queue/jobs", params={"job_id": job})))


def test_read_only_worker_cannot_claim_and_global_cap_is_rechecked(pilot, monkeypatch):
    api, engine, settings, path, lookup, body, job = pilot
    readonly = settings.model_copy(update={"desktop_replicate_only": True, "media_generation_enabled": False})
    forbidden = lambda req: pytest.fail("No network")
    run(readonly, engine, monkeypatch, forbidden)
    assert ok(api.get(path, params=lookup))["state"] == "QUEUED"
    budget.set_paid_ai(engine, enabled=True, daily_cap_micros=49_999, monthly_cap_micros=50_000,
                       actor="ui", time_zone=gen.BUDGET_TIME_ZONE)
    run(settings, engine, monkeypatch, forbidden)
    assert ok(api.get(path, params=lookup))["state"] == "FAILED"
    with engine.connect() as conn:
        assert not conn.scalar(select(AICall.id).where(AICall.job_id == job))
