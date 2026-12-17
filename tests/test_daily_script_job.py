from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import timedelta
from uuid import uuid4

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.core.ids import hash_payload
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_script as service
from factory.backend.workers.context import JobContext
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_social_daily import DAY, api_daily, configure, ok, prepare


@pytest.fixture
def source(studio, monkeypatch):
    api, engine = studio
    actor, _ = character(api)
    sheet = str(uuid4())
    ok(api.put(f"{ROOT}/plans/{sheet}?expected=0", json={**plan(actor), "language": "ru"}, headers=UI))
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")
    base = api_daily("gaming") + f"/entries/{entry['id']}"
    packet = ok(api.get(base + "/production.json"))
    runtime = dict(available=True, reason=None, model=service.local_script.MODEL, model_sha256=service.local_script.MODEL_SHA)
    monkeypatch.setattr(service.local_script, "runtime_status", lambda: runtime)
    return api, engine, base + "/script-proposal", packet, runtime


def proposal(packet, seed):
    result = {k:packet[k] for k in ("account_slug", "entry_id", "packet_sha256", "plan_id", "plan_version", "plan_sha256", "language")}
    result.update(schema="factory.local-script.v1", character_id=packet["cast"][0]["id"],
                  character_version=packet["cast"][0]["version"], shots=[{"scene":"Лес","action":"Шаг","dialogue":"Вижу свет"}]*3,
                  provenance={"model_sha256":service.local_script.MODEL_SHA, "seed":seed})
    return {**result, "proposal_sha256":hash_payload(result)}


def test_import_uses_the_current_language_originality_and_model_contract_without_enqueue(source):
    api, engine, path, packet, runtime = source
    model = service.local_script
    body = proposal(packet, 3)
    body["shots"] = [
        {"scene":"Утро", "action":"Открывает ящик", "dialogue":"Слышишь стук?"},
        {"scene":"Полка", "action":"Ищет ключ", "dialogue":"Он внутри."},
        {"scene":"Дверь", "action":"Отдаёт ключ", "dialogue":"Теперь твоя очередь."},
    ]
    body["provenance"].update(model=model.MODEL, model_revision=model.REVISION,
                              runner_sha256=model.RUNNER_SHA, runner_build=model.BUILD)
    def submit():
        body["proposal_sha256"] = hash_payload({k:v for k,v in body.items() if k!="proposal_sha256"})
        return api.post(path+"/validate", headers=UI, json=body)
    assert submit().json()["proposal_sha256"] == body["proposal_sha256"]
    body["provenance"]["model"] = "different-model"
    assert submit().json()["detail"]["code"] == "SCRIPT_MODEL_CHANGED"
    body["provenance"]["model"] = model.MODEL
    body["shots"][0]["action"] = "Идёт домой 看"
    assert submit().json()["detail"]["code"] == "SCRIPT_RESPONSE_TEXT"
    for row in body["shots"]:
        row.update(action="Шаг", dialogue="Слышишь стук?")
    assert submit().json()["detail"]["code"] == "SCRIPT_REPEATS_STORYBOARD"
    assert ok(api.get(path))["state"] == "NOT_STARTED"


def test_queue_requires_current_scope_model_and_exact_packet(source):
    api, engine, path, packet, runtime = source
    assert ok(api.get(path))["state"] == "NOT_STARTED"
    body = {"packet_sha256":packet["packet_sha256"]}
    assert api.post(path, json=body).status_code == 403
    assert api.post(path, json={**body, "path":"ignored"}, headers=UI).status_code == 422
    assert api.post(path.replace("/gaming/", "/food/"), json=body, headers=UI).status_code == 404
    assert api.post(path, json={"packet_sha256":"0"*64}, headers=UI).json()["detail"]["code"] == "SCRIPT_PACKET_STALE"
    runtime.update(available=False, reason="SCRIPT_MODEL_MISSING_OR_SIZE")
    assert not ok(api.get(path))["model_available"]
    assert api.post(path, json=body, headers=UI).json()["detail"]["code"] == "SCRIPT_MODEL_MISSING_OR_SIZE"
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == service.STAGE)) == 0


def test_replay_restart_and_exact_scoped_result(source, migrated, monkeypatch):
    api, engine, path, packet, runtime = source
    body = {"packet_sha256":packet["packet_sha256"]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(lambda _: ok(api.post(path, json=body, headers=UI))["job_id"], range(6)))
    job, = set(ids)
    calls = []

    def run(engine, slug, doc, *, seed, cancel):
        assert slug == "gaming" and doc == packet and not cancel.is_set()
        calls.append(seed)
        return proposal(packet, seed)

    monkeypatch.setattr(service.local_script, "generate_draft", run)
    monkeypatch.setattr(JobContext, "gpu", lambda self: nullcontext())
    assert Worker(migrated, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job) == 0
    with TestClient(create_app(migrated)) as fresh:
        current = ok(fresh.get(path, params={"job_id":job}))
        assert len(calls) == 1 and current["state"] == "COMPLETED" and current["proposal"] == proposal(packet, calls[0])
        runtime.update(available=False, reason="SCRIPT_RUNTIME_MISSING")
        assert ok(fresh.post(path, json=body, headers=UI))["proposal"] == current["proposal"]
        queue = ok(fresh.get("/api/queue/jobs", params={"account":"gaming"}))["jobs"]
        assert next(j for j in queue if j["id"] == job)["result"] is None
        second = prepare(fresh, "gaming", DAY+timedelta(days=1))
        assert fresh.get(path.replace(packet["entry_id"],second["id"]),params={"job_id":job}).status_code == 404
        assert fresh.get(path.replace("/gaming/","/food/"),params={"job_id":job}).status_code == 404
        # An existing result remains private when the current character can no longer be used.
        with monkeypatch.context() as denied:
            def reject_packet(*_):
                raise ValueError("SCRIPT_FICTIONAL_CHARACTER_REQUIRED")
            denied.setattr(service.local_script, "validate_packet", reject_packet)
            assert ok(fresh.get(path, params={"job_id":job}))["proposal"] is None
            assert ok(fresh.post(path, json=body, headers=UI))["error_code"] == "SCRIPT_FICTIONAL_CHARACTER_REQUIRED"
        with engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(CreativeVersion).where(CreativeVersion.kind=="plan")) == 1
            stored = conn.execute(select(Job.resource_class, Job.attempts).where(Job.id==job)).one()
            assert tuple(stored) == ("GPU", 1)
        tampered = {**current["proposal"],"entry_id":second["id"]}
        with write_transaction(engine) as conn:
            conn.execute(Job.__table__.update().where(Job.id==job).values(result=tampered))
        assert fresh.get(path,params={"job_id":job}).json()["detail"]["code"] == "SCRIPT_RESULT_CHANGED"


def test_cancelled_worker_cannot_publish_or_auto_retry(source, migrated, monkeypatch):
    api, engine, path, packet, _ = source
    body = {"packet_sha256":packet["packet_sha256"]}
    job = ok(api.post(path, json=body, headers=UI))["job_id"]
    monkeypatch.setattr(JobContext, "gpu", lambda self: nullcontext())

    def cancel_job(_, slug, doc, *, seed, cancel):
        assert JobQueue(engine).cancel(job)
        return proposal(doc, seed)

    monkeypatch.setattr(service.local_script, "generate_draft", cancel_job)
    assert Worker(migrated, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job) == 0
    result = ok(api.post(path, json=body, headers=UI))
    assert result["state"] == "CANCELLED" and result["proposal"] is None
    replay = ok(api.post(path, json={**body,"previous_job_id":job}, headers=UI))
    assert replay["job_id"] != job and replay["state"] == "QUEUED"
    assert ok(api.post(path, json={**body,"previous_job_id":job}, headers=UI)) == replay
