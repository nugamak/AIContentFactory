"""Real FFmpeg, queue and Review. No models, approval decisions or publication."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.database.models import ContentItem, Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import connection_tools as tools, daily_assembly
from factory.backend.workers.runner import Worker
from tests.loopback_client import TestClient
from test_creative_library import ROOT, UI, studio
from test_creative_reference_cut import story
from test_daily_assembly import add_recording, request_for
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import ok

CATALOG = "/api/accounts/gaming/connections/tools"
CONSENT = {"confirmed": True, "max_external_cost_usd_micros": 0}


def post(api, path, body):
    return ok(api.post(path, headers=UI, json=body))


def worker(settings, engine):
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0


def run_body(pin):
    return {**CONSENT, "version": pin["version"], "sha256": pin["sha256"]}


def test_ports_scope_and_absence(studio, migrated, tmp_path):
    api, _ = studio
    docs = (Path(__file__).parents[1] / "docs/WORKFLOW_CONTRACT.md").read_text(encoding="utf-8")
    ports = json.loads(docs.split("## H.")[1].split("```json")[1].split("```")[0])
    catalog = ok(api.get(CATALOG))
    assert catalog["schema"] == "factory.tools/1" and catalog["checked_at"]
    first, second = catalog["tools"]
    assert first["connection_id"] != second["connection_id"]
    assert first["capability_sha256"] != second["capability_sha256"]
    assert all(t["input_schema"] == ports["input_schema"] and t["output_schema"] == ports["output_schema"]
               for t in (first, second))
    food = CATALOG.replace("gaming", "food")
    assert ok(api.get(food))["tools"][0]["capability_sha256"] != first["capability_sha256"]
    absent = migrated.model_copy(update={"ffmpeg_dir": tmp_path, "daily_edit_connections": {"gaming": ["ffmpeg-aac96"]}})
    with TestClient(create_app(absent)) as client:
        only, = ok(client.get(CATALOG))["tools"]
        assert only["readiness"] == "UNAVAILABLE" and only["error_code"]
        assert ok(client.get(food))["tools"] == []
        assert str(tmp_path) not in str(only)


@pytest.fixture
def saved(story, migrated):
    api, engine, _, _, _, _ = story
    settings = media_settings(migrated)
    tools_or_skip(settings)
    root, body = request_for(story)
    job = post(api, root, add_recording(api, body))["job_id"]
    worker(settings, engine)
    receipt = ok(api.get(root))["receipt"]
    assert receipt and "workflow" not in receipt
    connections = ok(api.get(CATALOG))["tools"]
    assert all(t["readiness"] == "READY" for t in connections)

    def offer(index):
        tool = next(t for t in connections if t["audio_kbps"] == (96, 128)[index])
        return {**CONSENT, "source_job_id": job, "source_sha256": receipt["sha256"],
                "connection_id": tool["connection_id"], "capability_sha256": tool["capability_sha256"],
                "expected_version": index}

    return settings, root, receipt, offer


def test_switch_resume_and_review(story, saved):
    api, engine, *_ = story
    settings, root, source, offer = saved
    path = root + "/workflow"
    one = post(api, path, offer(0))
    assert one["version"] == 1 and post(api, path, offer(0)) == one
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == daily_assembly.STAGE)) == 1
    run = path + "/run"
    lookup = {"version": one["version"], "sha256": one["sha256"]}
    pending = api.get(run, params=lookup)
    assert pending.headers["cache-control"] == "private, no-store"
    assert ok(pending)["state"] == "NOT_STARTED"
    assert api.get(run, params=lookup | {"sha256": "0"*64}).status_code == 409
    assert api.get(run.replace("gaming", "food"), params=lookup).status_code == 404
    assert api.get(run, params=lookup | {"version": 0}).status_code == 422
    key = post(api, run, run_body(one))["job_id"]
    assert ok(api.get(run, params=lookup))["run_id"] == key
    queue = JobQueue(engine)
    lost = queue.lease("interrupted", ResourceClass.CPU, job_id=key)
    queue.start(lost)
    assert queue.reclaim_owned_by("interrupted", reason="simulated loss",
                                  now=lost.expires_at - timedelta(days=1)) == [key]
    with pytest.raises(LeaseLost):
        queue.complete(lost, {})
    with TestClient(create_app(settings)) as client:
        assert post(client, run, run_body(one))["job_id"] == key
        worker(settings, engine)
        a = ok(client.get(root, params={"job_id": key}))
        assert a["state"] == "COMPLETED", a
        two = post(client, path, offer(1))
        assert ok(client.get(path))["versions"] == [two, one]
        with ThreadPoolExecutor(3) as pool:
            bkey, = set(pool.map(lambda _: post(client, run, run_body(two))["job_id"], range(3)))
        assert bkey != key
        worker(settings, engine)
    with TestClient(create_app(settings)) as client:
        b = ok(client.get(root, params={"job_id": bkey}))
        assert a == post(client, run, run_body(one))
        assert b["state"] == "COMPLETED", b
        assert b["receipt"]["sha256"] != a["receipt"]["sha256"]
        links = {}
        assert ok(client.get(run, params=lookup))["review"] is None
        for result, pin in [(a, one), (b, two)]:
            receipt = result["receipt"]
            assert receipt["workflow"] == pin and receipt["frames"] == source["frames"]
            assert receipt["narration"] == source["narration"]
            assert [r["action"] for r in receipt["segments"]] == ["reuse"] * 3
            data = client.get(root + "/video", params={"job_id": result["job_id"]})
            assert sha256(data.content).hexdigest() == receipt["sha256"]
            review = post(client, root + "/review", {"job_id": result["job_id"], "sha256": receipt["sha256"],
                          "rights_confirmed": True, "audio_intent": "AUDIBLE"})
            links[pin["version"]] = review
            with engine.connect() as conn:
                assert conn.execute(select(ContentItem.current_review_decision_id)
                                    .where(ContentItem.id == review["item_id"])).one() == (None,)
        assert ok(client.get(root, params={"job_id": offer(0)["source_job_id"]}))["receipt"] == source
    # Fresh app, disconnected providers. Reads do not require a tool, enqueue or approve anything.
    with TestClient(create_app(settings.model_copy(update={"daily_edit_connections": {}}))) as client:
        for record, pin, attempts in [(a, one, 2), (b, two, 1)]:
            found = ok(client.get(run, params={"version": pin["version"], "sha256": pin["sha256"]}))
            assert found["schema"] == "factory.run/1" and found["node_id"] == "daily.finalize"
            assert found["run_id"] == record["job_id"] and found["attempts"] == attempts
            assert found["output"] == {k: record["receipt"][k] for k in ("sha256", "size_bytes")}
            assert found["review"] == links[pin["version"]] and found["state"] == "COMPLETED"
            assert "payload" not in found and "receipt" not in found
        assert links[1] != links[2]
        assert client.get(run.replace("gaming", "food"), params=lookup).status_code == 404
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == daily_assembly.STAGE)) == 3


def test_refuse_stale_foreign_unknown_and_recheck_grants(story, saved, monkeypatch):
    api, engine, _, _, actor, character = story
    settings, root, source, offer = saved
    path = root + "/workflow"
    foreign = path.replace("gaming", "food")
    assert api.get(foreign).status_code == 404
    assert api.post(foreign, headers=UI, json=offer(0)).status_code >= 400
    for changes in ({"confirmed": False}, {"source_sha256": "1"*64}, {"max_external_cost_usd_micros": 1},
                    {"connection_id": "unregistered"}, {"capability_sha256": "0"*64}, {"expected_version": 1},
                    {"command": "ignored"}, {"source_job_id": "1"*26}):
        assert api.post(path, headers=UI, json=offer(0) | changes).status_code in {404, 409, 422}
    assert ok(api.get(path))["versions"] == []
    pin = post(api, path, offer(0))
    run = path + "/run"
    body = run_body(pin)
    for changes in ({"max_external_cost_usd_micros": False}, {"version": 2}, {"sha256": "0"*64}, {"confirmed": False}):
        assert api.post(run, headers=UI, json=body | changes).status_code in {409, 422}
    assert api.post(foreign+"/run", headers=UI, json=body).status_code >= 400
    with monkeypatch.context() as change:
        change.setattr(tools.ffmpeg, "fingerprint", lambda *args, **kwargs: None)
        assert api.post(run, headers=UI, json=body).status_code == 409
    available = ok(api.get(CATALOG))["tools"]
    selected = next(t for t in available if t["audio_kbps"] == 96)
    for patch, error in (({"cost": None}, "CUT_TOOL_BUDGET"),
                         ({"external_calls": True}, "CUT_TOOL_BUDGET"),
                         ({"input_schema": {}}, "CUT_TOOL_INCOMPATIBLE"),
                         ({"output_schema": {}}, "CUT_TOOL_INCOMPATIBLE")):
        with monkeypatch.context() as change:
            change.setattr(tools, "inspect", lambda *args, **kwargs: [selected | patch])
            assert api.post(run, headers=UI, json=body).json()["detail"]["code"] == error
    job = post(api, run, body)["job_id"]
    ok(api.put(f"{ROOT}/characters/{actor}?expected=1", json={**character, "references": []}, headers=UI))
    worker(settings, engine)
    record = ok(api.get(root, params={"job_id": job}))
    assert record["state"] == "FAILED" and record["error_code"] == "CUT_REFERENCE_PERMISSION_REQUIRED"
    assert api.post(run, headers=UI, json=body).status_code == 409


def test_cancel_is_not_a_retry_and_worker_rechecks_scope(story, saved):
    api, engine, *_ = story
    settings, root, _, offer = saved
    path = root + "/workflow"
    first = run_body(post(api, path, offer(0)))
    key = post(api, path + "/run", first)["job_id"]
    assert JobQueue(engine).cancel(key)
    assert post(api, path + "/run", first)["state"] == "CANCELLED"
    cancelled = ok(api.get(path + "/run", params={k: first[k] for k in ("version", "sha256")}))
    assert cancelled["state"] == "CANCELLED" and cancelled["review"] is None
    second = run_body(post(api, path, offer(1)))
    job = post(api, path + "/run", second)["job_id"]
    worker(settings.model_copy(update={"daily_edit_connections": {}}), engine)
    failure = ok(api.get(root, params={"job_id": job}))
    assert failure["state"] == "FAILED" and failure["error_code"] == "CUT_TOOL_UNAVAILABLE"
    failed = ok(api.get(path + "/run", params={k: second[k] for k in ("version", "sha256")}))
    assert failed["run_id"] == job and failed["error_code"] == "CUT_TOOL_UNAVAILABLE"
    assert failed["review"] is None and failed["output"] is None
