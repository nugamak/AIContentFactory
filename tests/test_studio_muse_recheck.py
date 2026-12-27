"""One explicit status check on the original operation after automatic polling expired."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256

import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, AuditLog, Job
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_muse
from factory.backend.workers.context import JobContext
from test_studio_muse import UI, execute, media_settings, ok, prepare, studio
from test_studio_muse_poll import replies


def expire(studio, settings, monkeypatch, faults):
    api, db = studio
    url, body, job = prepare(api, "normal")
    now = utcnow().replace(microsecond=0)
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    replies(monkeypatch, faults)
    execute(settings, db, job)
    waiting = ok(api.get(url))
    payload = dict(body, job_id=job, operation_id=waiting["operation_id"])
    assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    now = datetime.fromisoformat(waiting["poll_wait"]["deadline_at"])
    db.dispose()
    execute(settings, db, job)
    held = ok(api.get(url))
    assert held["phase"] == "CHECK_REQUIRED" and held["counts"] == waiting["counts"]
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == held
    return url, job, payload, now


@pytest.mark.parametrize("event,code", [("status", 429), ("content", 503)])
def test_full_retry_floor_and_one_manual_resume_to_review(studio, migrated, monkeypatch, event, code):
    api, db = studio
    url, job, payload, deadline = expire(studio, migrated, monkeypatch, [(event, code, "645")])
    due = deadline + timedelta(seconds=45)
    held = ok(api.get(url))
    assert held["recheck"] == {"eligible": False, "available_at": due.isoformat()}

    def check(**overrides):
        return api.post(url + "/recheck", headers=UI, json=dict(payload, **overrides))

    monkeypatch.setattr(studio_muse, "utcnow", lambda: due - timedelta(seconds=1))
    assert check().status_code == 409
    monkeypatch.setattr(studio_muse, "utcnow", lambda: due)
    assert ok(api.get(url))["recheck"]["eligible"]
    assert api.post(url.replace("gaming", "food") + "/recheck", headers=UI, json=payload).status_code == 404
    assert check(confirmed=False).status_code == check(prompt="extra").status_code == 422
    assert check(sha256="0"*64).status_code == check(job_id="1"*26).status_code == 409
    assert check(operation_id="video_different").status_code == 409
    set_kill_switch(db, True, actor="test")
    assert check().status_code == 409
    set_kill_switch(db, False, actor="test")
    with ThreadPoolExecutor(3) as pool:
        assert sorted(pool.map(lambda _: check().status_code, range(3))) == [200, 409, 409]
    db.dispose()
    queued = ok(api.get(url))
    assert queued["phase"] == "RECHECK_QUEUED" and queued["counts"] == held["counts"]
    with db.connect() as conn:
        assert conn.scalar(select(Job.result).where(Job.id == job))["poll_deadline"] == deadline.timestamp()
    execute(migrated, db, job)
    with db.connect() as conn:
        render = conn.execute(select(Job.id).where(Job.stage == "s2.approval_render")).scalar_one()
        call = conn.execute(select(AICall.state, AICall.error_class).where(AICall.job_id == job)).one()
        assert call == ("SUCCESS", None)
    execute(media_settings(migrated), db, render)
    execute(migrated, db, job)
    db.dispose()
    ready = ok(api.get(url))
    assert ready["job_id"] == job and ready["operation_id"] == payload["operation_id"]
    assert ready["phase"] == "READY" and not ready["recheck"] and check().status_code == 409
    assert ready["counts"] == dict(create=1, status=2, content=1 + (event == "content"))
    item = ready["review"]["item_id"]
    route = f"/api/accounts/gaming/content-items/{item}/approval-renders/{ready['master']['id']}"
    assert sha256(api.get(route).content).hexdigest() == ready["master"]["sha256"]
    assert api.get(route.replace("gaming", "food")).status_code == 404


@pytest.mark.parametrize("fault", [("status", 200, "queued"), ("status", 503, "60"), ("content", 429, "20")])
def test_recheck_does_not_restart_the_polling_loop(studio, migrated, monkeypatch, fault):
    api, db = studio
    url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 200, "in_progress"), fault])
    ok(api.post(url + "/recheck", headers=UI, json=payload))
    execute(migrated, db, job)
    held = ok(api.get(url))
    assert held["state"] == "FAILED" and held["phase"] == "CHECK_REQUIRED" and not held["recheck"]
    assert held["counts"] == dict(create=1, status=2, content=int(fault[0] == "content"))
    assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    execute(migrated, db, job)
    assert ok(api.get(url)) == held


def test_missing_delay_and_missing_acknowledgement_fail_closed(studio, migrated, monkeypatch):
    api, db = studio
    url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 429, "9"*5000)])
    for legacy in (False, True):
        if legacy:
            with write_transaction(db) as conn:
                data = conn.scalar(select(Job.result).where(Job.id == job))
                del data["recheck_after"]
                conn.execute(update(Job).where(Job.id == job).values(result=data))
        assert ok(api.get(url))["recheck"] == {"eligible": False, "available_at": None}
        assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    with write_transaction(db) as conn:
        conn.execute(update(AICall).where(AICall.job_id == job).values(provider_meta={}))
    assert not ok(api.get(url))["recheck"]
    assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409


@pytest.mark.parametrize("stop", ["cancel", "binding", "crash"])
def test_recheck_revalidates_and_cannot_replay_after_interrupt(studio, migrated, monkeypatch, stop):
    api, db = studio
    url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 200, "in_progress")])
    ok(api.post(url + "/recheck", headers=UI, json=payload))
    if stop == "cancel":
        assert ok(api.post(f"/api/queue/jobs/{job}/cancel", headers=UI))["cancelled"]
    elif stop == "binding":
        with write_transaction(db) as conn:
            conn.execute(update(AICall).where(AICall.job_id == job).values(request_sha256="0"*64))
    else:
        queue = JobQueue(db)
        lease = queue.lease("crash", ResourceClass.CPU, job_id=job)
        queue.start(lease)
        def interrupt(*args):
            raise SystemExit
        with monkeypatch.context() as patch:
            patch.setattr(studio_muse, "_attach", interrupt)
            with pytest.raises(SystemExit):
                studio_muse._recheck_once(JobContext(lease, migrated, db, "crash", None), None, None)
        assert queue.reclaim_owned_by("crash", reason="interrupted") == [job]
    execute(migrated, db, job)
    assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    with db.connect() as conn:
        events = conn.scalars(select(AuditLog.action).where(AuditLog.entity_type == "muse_mock",
                              AuditLog.entity_id == job)).all()
        assert sorted(events) == ["create", "status"]


@pytest.mark.parametrize("case", ["lost", "cancel", "denied"])
def test_only_accepted_timeout_allows_the_action(studio, migrated, monkeypatch, case):
    api, db = studio
    url, body, job = prepare(api, "lost" if case == "lost" else "normal")
    if case != "lost":
        replies(monkeypatch, [("status", 429 if case == "cancel" else 403, "15")])
    execute(migrated, db, job)
    if case == "cancel":
        assert ok(api.post(f"/api/queue/jobs/{job}/cancel", headers=UI))["cancelled"]
    before = ok(api.get(url))
    assert not before["recheck"]
    payload = dict(body, job_id=job, operation_id=before["operation_id"] or "video_guessed")
    assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    assert ok(api.get(url)) == before
