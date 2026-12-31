"""An upgraded offline model cannot inherit a schedule or replace a received operation."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from factory.backend.creative import muse
from factory.backend.database.models import AICall, Job
from factory.backend.services import studio_muse, video_workflow as workflow
from test_studio_muse import prepare as restart_plan
from test_studio_video_workflow import (
    ROOT, VIDEO, UI, count, execute, offline_only, ok, post, prepare, request, studio,
)


def test_model_change_cannot_retarget_pending_launch(studio, migrated, monkeypatch):
    api, db = studio
    now = datetime(2031, 3, 5, 6, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(workflow, "utcnow", lambda: now)
    monkeypatch.setattr(workflow.daily, "_timezone", lambda *_: "Asia/Tashkent")
    plan = ok(post(api, VIDEO, prepare(api)))
    path = VIDEO + "/" + plan["id"]
    body = request(plan, "2031-03-05T12:01")
    accepted = ok(post(api, path + "/run", body))
    job_id = accepted["job_id"]
    assert accepted["connection"]["model"] == muse.MODEL
    assert accepted["scheduled_at"] == (now + timedelta(minutes=2)).isoformat()
    now += timedelta(minutes=2)
    with monkeypatch.context() as upgrade:
        upgrade.setattr(muse, "MODEL", "offline-model-change")
        assert post(api, path + "/run", body).status_code == 409
        execute(migrated, db, job_id)
        with db.connect() as conn:
            state, message = conn.execute(select(Job.state, Job.last_error).where(Job.id == job_id)).one()
            assert state == "FAILED" and "MUSE_WORKFLOW_CHANGED" in message
        assert api.post(f"/api/queue/jobs/{job_id}/retry", headers=UI).status_code == 409
    assert ok(api.get(path)) == accepted
    assert ok(post(api, path + "/run", body)) == accepted
    previous = ok(api.get(ROOT + "/" + plan["doc"]))
    assert previous["job_id"] == job_id and previous["state"] == "FAILED"
    assert previous["counts"] == dict(create=0, status=0, content=0)
    assert count(db, Job) == 1 and not count(db, AICall)


def test_model_change_cannot_replace_an_accepted_operation(studio, migrated, monkeypatch):
    api, db = studio
    url, body, job_id = restart_plan(api, "restart")
    monkeypatch.setattr(studio_muse, "_session", lambda: "first")
    execute(migrated, db, job_id)
    before = ok(api.get(url))
    assert before["phase"] == "WAIT_RESTART" and before["operation_id"]
    assert before["counts"] == dict(create=1, status=0, content=0)
    # Compare the entire original call, including its provider receipt and cost fields.
    with db.connect() as conn:
        call = conn.execute(select(AICall.__table__)).one()
    with monkeypatch.context() as upgrade:
        upgrade.setattr(muse, "MODEL", "offline-model-change")
        upgrade.setattr(studio_muse, "_session", lambda: "second")
        assert post(api, url + "/run", body).status_code == 409
        execute(migrated, db, job_id)
        with db.connect() as conn:
            assert conn.execute(select(AICall.__table__)).one() == call
            assert "MUSE_WORKFLOW_CHANGED" in conn.scalar(select(Job.last_error).where(Job.id == job_id))
        assert api.post(f"/api/queue/jobs/{job_id}/retry", headers=UI).status_code == 409
    after = ok(api.get(url))
    assert after["state"] == "FAILED" and not after["master"]
    assert after["operation_id"] == before["operation_id"] and after["counts"] == before["counts"]
    assert ok(post(api, url + "/run", body))["job_id"] == job_id
    assert ok(api.get(url)) == after
    assert count(db, Job) == count(db, AICall) == 1
