"""Studio's offline Muse route, including the actual CPU and exact-master path."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256

from sqlalchemy import select, update

from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, Job
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_muse
from factory.backend.workers.runner import Worker
from test_creative_library import UI, studio
from test_pipeline_prepare import media_settings
from test_social_daily import ok

ROOT = "/api/accounts/gaming/studio/muse"


def prepare(api, scenario):
    post = lambda url, **body: api.post(url, headers=UI, json=body)
    assert not ok(api.get(ROOT))["connected"]
    assert post(ROOT, prompt="sample", scenario=scenario).status_code == 409
    assert ok(post(ROOT + "/connect"))["connected"]
    data = ok(post(ROOT, prompt="sample", scenario=scenario))
    url = ROOT + "/" + data["id"]
    assert not ok(api.get(url))["job_id"]
    assert api.get(url.replace("gaming", "food")).status_code == 404
    run = url + "/run"
    body = {"sha256": data["sha256"], "confirmed": True}
    assert post(run, **dict(body, confirmed=False)).status_code == 422
    assert post(run, **dict(body, sha256="d"*64)).status_code == 409
    assert post(run.replace("gaming", "food"), **body).status_code == 404
    with ThreadPoolExecutor(3) as pool:
        ids = list(pool.map(lambda _: ok(post(run, **body))["job_id"], range(3)))
    assert len(set(ids)) == 1
    return url, body, ids[0]


def execute(settings, db, job):
    with write_transaction(db) as conn:
        conn.execute(update(Job).where(Job.id == job).values(next_attempt_at=utcnow()-timedelta(seconds=5)))
    Worker(settings, db, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run(job_id=job)
    with db.connect() as conn:
        row = conn.execute(select(Job.state, Job.last_error).where(Job.id == job)).one()
        print(row)


def test_lost_response_studio_and_queue_cannot_resubmit(studio, migrated):
    api, db = studio
    url, body, job = prepare(api, "lost")
    execute(migrated, db, job)
    info = ok(api.get(url))
    assert info["phase"] == "OUTCOME_UNKNOWN" and info["state"] == "FAILED", info
    assert not info["operation_id"] and not info["review"]
    assert info["counts"] == {"create": 1, "status": 0, "content": 0}
    assert ok(api.post(url+"/run", headers=UI, json=body))["job_id"] == job
    assert api.post(ROOT, headers=UI, json=dict(prompt=" sample ", scenario="normal")).status_code == 409
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == info


def test_saved_id_resumes_exact_master(studio, migrated, monkeypatch):
    api, db = studio
    url, body, job = prepare(api, "restart")
    monkeypatch.setattr(studio_muse, "_session", lambda: "first")
    execute(migrated, db, job)
    before = ok(api.get(url))
    assert before["phase"] == "WAIT_RESTART" and before["operation_id"], before
    assert before["counts"] == {"create": 1, "status": 0, "content": 0}
    monkeypatch.setattr(studio_muse, "_session", lambda: "second")
    execute(migrated, db, job)
    after = ok(api.get(url))
    assert after["phase"] == "MASTER", after
    with db.connect() as conn:
        render = conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
        assert render
        assert conn.scalar(select(AICall.output_sha256).where(AICall.job_id == job)) == after["source_sha256"]
        assert conn.scalar(select(Artifact.sha256).where(Artifact.id == job)) == after["source_sha256"]
    # Reproduce the low-disk hold independently of the runner's free capacity.
    # Only the render retries. Keep both the operation and the downloaded source.
    execute(migrated.model_copy(update={"disk_critical_gb": 10**9}), db, render)
    with db.connect() as conn:
        held = conn.execute(select(Job.state, Job.last_error).where(Job.id == render)).one()
    assert held.state == "RETRY_SCHEDULED" and "not enough free disk space" in held.last_error
    assert ok(api.get(url)) == after
    # Reuse the standard tiny-media test profile. The actual output-size check remains active.
    execute(media_settings(migrated), db, render)
    execute(migrated, db, job)
    ready = ok(api.get(url))
    assert ready["phase"] == "READY" and ready["master"], ready
    assert ready["counts"] == dict(create=1, status=1, content=1)
    assert ready["operation_id"] == before["operation_id"]
    item = ready["review"]["item_id"]
    master = f"/api/accounts/gaming/content-items/{item}/approval-renders/{ready['master']['id']}"
    response = api.get(master)
    assert response.status_code == 200 and sha256(response.content).hexdigest() == ready["master"]["sha256"]
    assert api.get(master.replace("gaming", "food")).status_code == 404
    assert ok(api.post(url+"/run", headers=UI, json=body))["job_id"] == job
    assert ok(api.get(url)) == ready


def test_foreign_operation_cannot_be_fetched(studio, migrated, monkeypatch):
    api, db = studio
    url, body, job = prepare(api, "restart")
    monkeypatch.setattr(studio_muse, "_session", lambda: "first")
    execute(migrated, db, job)
    food = ROOT.replace("gaming", "food")
    ok(api.post(food + "/connect", headers=UI))
    other = ok(api.post(food, headers=UI, json=dict(prompt="sample", scenario="restart")))
    target = food + "/" + other["id"]
    job2 = ok(api.post(target + "/run", headers=UI, json=dict(body, sha256=other["sha256"])))["job_id"]
    assert job != job2
    execute(migrated, db, job2)
    op2 = ok(api.get(target))["operation_id"]
    assert op2 and op2 != ok(api.get(url))["operation_id"]
    with write_transaction(db) as conn:
        conn.execute(update(AICall).where(AICall.job_id == job).values(provider_meta={"id": op2, "session": "first"}))
    assert api.get(url).status_code == 409
    monkeypatch.setattr(studio_muse, "_session", lambda: "second")
    execute(migrated, db, job)
    with db.connect() as conn:
        assert conn.scalar(select(Job.state).where(Job.id == job)) == "FAILED"
        assert not conn.scalar(select(Artifact.id).where(Artifact.id == job))
    assert ok(api.get(target))["counts"] == dict(create=1, status=0, content=0)


def test_lost_after_dispatch_before_ack_reclaim(studio, migrated, monkeypatch):
    from factory.backend.jobs.queue import JobQueue
    from factory.backend.workers.context import JobContext
    from factory.backend.creative.muse import MuseVideo
    import pytest
    api, db = studio
    url, body, job = prepare(api, "normal")
    queue = JobQueue(db)
    lease = queue.lease("crash", ResourceClass.CPU, job_id=job)
    queue.start(lease)
    create = MuseVideo.create

    def crash(*args):
        create(*args)
        raise SystemExit

    with monkeypatch.context() as patch:
        patch.setattr(MuseVideo, "create", crash)
        with pytest.raises(SystemExit):
            studio_muse._dispatch(JobContext(lease, migrated, db, "crash", None), studio_muse._tools(migrated))
    assert queue.reclaim_owned_by("crash", reason="interrupted") == [job]
    execute(migrated, db, job)
    info = ok(api.get(url))
    assert info["phase"] == "OUTCOME_UNKNOWN" and info["state"] == "FAILED"
    assert info["counts"] == dict(create=1, status=0, content=0)
    assert ok(api.post(url+"/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
