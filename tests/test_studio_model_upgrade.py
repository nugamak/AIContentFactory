"""An upgraded offline model cannot inherit a schedule or replace a received operation."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from sqlalchemy import select, update

from factory.backend.creative import muse
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.models import AICall, Artifact, Job
from factory.backend.services import studio_muse, video_workflow as workflow
from test_studio_muse import prepare as restart_plan
from test_studio_muse_recheck import expire
from test_studio_muse_source import finish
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
        assert ok(api.get(path)) == accepted
        assert api.get(path.replace("gaming", "food")).status_code == 404
        assert post(api, path + "/run", body).status_code == 409
        execute(migrated, db, job_id)
        with db.connect() as conn:
            state, message = conn.execute(select(Job.state, Job.last_error).where(Job.id == job_id)).one()
            assert state == "FAILED" and "MUSE_WORKFLOW_CHANGED" in message
        failed = ok(api.get(ROOT + "/" + plan["doc"]))
        assert failed["job_id"] == job_id and failed["state"] == "FAILED" and not failed["recheck"]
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
        assert ok(api.get(url)) == before
        assert post(api, url + "/run", body).status_code == 409
        execute(migrated, db, job_id)
        with db.connect() as conn:
            assert conn.execute(select(AICall.__table__)).one() == call
            assert "MUSE_WORKFLOW_CHANGED" in conn.scalar(select(Job.last_error).where(Job.id == job_id))
        saved = ok(api.get(url))
        assert saved["operation_id"] == before["operation_id"] and saved["state"] == "FAILED"
        assert not saved["recheck"] and "external_offer" not in saved
        assert api.post(f"/api/queue/jobs/{job_id}/retry", headers=UI).status_code == 409
    after = ok(api.get(url))
    assert after["state"] == "FAILED" and not after["master"]
    assert after["operation_id"] == before["operation_id"] and after["counts"] == before["counts"]
    assert ok(post(api, url + "/run", body))["job_id"] == job_id
    assert ok(api.get(url)) == after
    assert count(db, Job) == count(db, AICall) == 1


def test_previous_mock_model_reopens_only_the_bound_master(studio, migrated, monkeypatch):
    api, db = studio
    plan = ok(post(api, VIDEO, prepare(api)))
    path = VIDEO + "/" + plan["id"]
    url = ROOT + "/" + plan["doc"]
    launched = ok(post(api, path + "/run", request(plan)))
    job = launched["job_id"]
    execute(migrated, db, job)
    ready = finish(api, db, migrated, url, job)
    pin = ready["master"]
    item = "/api/accounts/gaming/content-items/" + ready["review"]["item_id"]
    mp4 = item + "/approval-renders/" + pin["id"]
    assert "external_offer" in ready
    monkeypatch.setattr(muse, "MODEL", "offline-model-change")
    assert ok(api.get(path)) == launched
    history = ok(api.get(url))
    assert history == {k: v for k, v in ready.items() if k != "external_offer"}
    assert ok(api.get(item + "/approval-render"))["approval_render"]["artifact_id"] == pin["id"]
    assert sha256(api.get(mp4).content).hexdigest() == pin["sha256"]
    for endpoint in (path, url, mp4):
        assert api.get(endpoint.replace("gaming", "food")).status_code == 404
    assert post(api, path + "/run", request(plan)).status_code == 409
    assert post(api, url + "/run", dict(confirmed=True, sha256=ready["sha256"])).status_code == 409
    # Even though the file still opens, the old model is not a valid new render request.
    assert post(api, item + "/approval-render", dict(edit_version_id=ready["review"]["edit_version_id"])).status_code == 409
    assert count(db, Job) == 2 and count(db, AICall) == 1
    with db.begin() as writer:
        writer.execute(update(Artifact).where(Artifact.id == job).values(rights_version=2))
    assert api.get(url).status_code == 409
    with db.begin() as writer:
        writer.execute(update(Artifact).where(Artifact.id == job).values(rights_version=1))
    assert ok(api.get(url)) == history
    with db.begin() as writer:
        writer.execute(update(Artifact).where(Artifact.id == pin["id"]).values(sha256="0" * 64))
    assert api.get(url).status_code == 409


def test_retired_mock_does_not_restore_unsent_or_untrusted_recipes(studio, monkeypatch):
    api, db = studio
    unstarted = ok(post(api, VIDEO, prepare(api)))
    current = prepare(api)
    current["graph"]["nodes"][-1]["note"] = "Second recording"
    plan = ok(post(api, VIDEO, current))
    path = VIDEO + "/" + plan["id"]
    ok(post(api, path + "/run", request(plan)))
    monkeypatch.setattr(muse, "MODEL", "offline-model-change")
    assert api.get(VIDEO + "/" + unstarted["id"]).status_code == 409
    assert api.get(ROOT + "/" + unstarted["doc"]).status_code == 409
    with db.begin() as writer:
        writer.execute(update(CreativeVersion).where(CreativeVersion.document_id == plan["doc"]).values(digest="0" * 64))
    assert api.get(path).status_code == api.get(ROOT + "/" + plan["doc"]).status_code == 409
    assert count(db, Job) == 1 and not count(db, AICall)


def test_old_timeout_cannot_offer_a_manual_resume(studio, migrated, monkeypatch):
    api, db = studio
    url, _, payload, _ = expire(studio, migrated, monkeypatch, [("status", 429, "1")])
    before = ok(api.get(url))
    assert before["recheck"]["eligible"]
    monkeypatch.setattr(muse, "MODEL", "offline-model-change")
    assert ok(api.get(url)) == dict(before, recheck=None)
    assert post(api, url + "/recheck", payload).status_code == 409
    assert ok(api.get(url))["counts"] == before["counts"]
    assert count(db, Job) == count(db, AICall) == 1


def test_history_does_not_trust_arbitrary_saved_model_names(studio, monkeypatch):
    api, db = studio
    with monkeypatch.context() as old:
        old.setattr(muse, "MODEL", "unrecognized-offline-model")
        plan = ok(post(api, VIDEO, prepare(api)))
        path = VIDEO + "/" + plan["id"]
        ok(post(api, path + "/run", request(plan)))
    assert api.get(path).status_code == 409
    assert api.get(ROOT + "/" + plan["doc"]).status_code == 409
    assert post(api, path + "/run", request(plan)).status_code == 409
    assert count(db, Job) == 1 and not count(db, AICall)
