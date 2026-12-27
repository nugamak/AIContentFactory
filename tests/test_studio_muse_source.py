"""One immutable media file, independent accepted Muse operations and Review versions."""
from hashlib import sha256

from sqlalchemy import select, update

from factory.backend.creative import muse
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.services import whole_review
from test_studio_muse import ROOT, UI, execute, media_settings, ok, prepare, studio


def submit(api, prompt, root=ROOT):
    data = ok(api.post(root, headers=UI, json={"prompt": prompt, "scenario": "normal"}))
    url = root + "/" + data["id"]
    body = {"sha256": data["sha256"], "confirmed": True}
    return url, body, ok(api.post(url+"/run", headers=UI, json=body))["job_id"]


def source_bytes(db, settings, job):
    with db.connect() as conn:
        account, path = conn.execute(select(Artifact.account_id, Artifact.rel_path).where(Artifact.id == job)).one()
    return MediaPaths(settings.media_dir).resolve_rel(account, path).read_bytes()


def finish(api, db, settings, url, job):
    with db.connect() as conn:
        child = conn.execute(select(Job.id).where(Job.stage == "s2.approval_render", Job.state == "QUEUED")).scalar_one()
    execute(media_settings(settings), db, child)
    execute(settings, db, job)
    info = ok(api.get(url))
    assert info["phase"] == "READY" and info["counts"] == dict(create=1, status=1, content=1)
    item, pin = info["review"]["item_id"], info["master"]
    path = f"/api/accounts/gaming/content-items/{item}/approval-renders/{pin['id']}"
    assert sha256(api.get(path).content).hexdigest() == pin["sha256"]
    assert api.get(path.replace("gaming", "food")).status_code == 404
    return info


def test_independent_results_for_repeated_bytes(studio, migrated, monkeypatch):
    api, db = studio
    a, _, first = prepare(api, "normal")
    execute(migrated, db, first)
    info = finish(api, db, migrated, a, first)
    data = source_bytes(db, migrated, first)
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    b, request, second = submit(api, "another operation")
    execute(migrated, db, second)
    pending = ok(api.get(b))
    assert pending["phase"] == "MASTER", pending
    assert pending["source_sha256"] == info["source_sha256"]
    assert pending["operation_id"] != info["operation_id"]
    assert all(pending["review"][k] != v for k, v in info["review"].items())
    db.dispose()
    after = finish(api, db, migrated, b, second)
    assert after["master"]["id"] != info["master"]["id"]
    assert ok(api.post(b+"/run", headers=UI, json=request))["job_id"] == second
    assert api.post(f"/api/queue/jobs/{second}/retry", headers=UI).status_code == 409
    assert ok(api.get(a)) == info and ok(api.get(b)) == after
    assert api.get(b.replace("gaming", "food")).status_code == 404
    with db.connect() as conn:
        assert conn.scalars(select(Artifact.id).where(Artifact.artifact_class == "SOURCE_LOCAL")).all() == [first]
        assert conn.scalars(select(PipelineRun.source_artifact_id)).all() == [first, first]
        assert set(conn.execute(select(AICall.job_id, AICall.output_sha256))) == {
            (first, info["source_sha256"]), (second, info["source_sha256"])}
    assert source_bytes(db, migrated, first) == data
    # Another account must retain its own physical source, even with the very same bytes.
    food = ROOT.replace("gaming", "food")
    ok(api.post(food + "/connect", headers=UI))
    c, _, third = submit(api, "another operation", food)
    execute(migrated, db, third)
    assert ok(api.get(c))["phase"] == "MASTER" and source_bytes(db, migrated, third) == data
    # No stale link from a substituted edit or an altered original attestation.
    with write_transaction(db) as conn:
        saved = conn.scalar(select(Job.result).where(Job.id == second))
        mixed = dict(saved["review"], edit_version_id=info["review"]["edit_version_id"])
    for change in ({"review": mixed}, {"review": None}, {"master": info["master"]},
                   {"master": {}}, {"master": {"id": after["master"]["id"]}}):
        with write_transaction(db) as conn:
            conn.execute(update(Job).where(Job.id == second).values(result=dict(saved, **change)))
        assert api.get(b).status_code == 409 and ok(api.get(a)) == info
    with write_transaction(db) as conn:
        conn.execute(update(Job).where(Job.id == second).values(result=saved))
        conn.execute(update(Artifact).where(Artifact.id == first).values(rights_version=2))
    assert api.get(b).status_code == api.get(a).status_code == 409
    assert ok(api.get(c))["phase"] == "MASTER"


def test_foreign_provenance_and_rights_stay_blocked(studio, migrated, monkeypatch):
    api, db = studio
    a, _, first = prepare(api, "normal")
    execute(migrated, db, first)
    data = source_bytes(db, migrated, first)
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    with db.connect() as conn:
        original = conn.scalar(select(Artifact.producer).where(Artifact.id == first))
    for label, change in (
        ("changed producer", {"producer": {"method": "UPLOAD"}}),
        ("newer rights", {"producer": original, "rights_version": 2}),
    ):
        with write_transaction(db) as conn:
            conn.execute(update(Artifact).where(Artifact.id == first).values(**change))
        url, request, job = submit(api, label)
        execute(migrated, db, job)
        db.dispose()
        info = ok(api.get(url))
        assert info["phase"] == "CHECK_REQUIRED" and info["state"] == "FAILED"
        assert info["blocking_reason"] == "SOURCE_CONFLICT"
        assert info["counts"] == dict(create=1, status=1, content=1)
        assert not any(info[k] for k in ("master", "review", "recheck"))
        assert ok(api.post(url+"/run", headers=UI, json=request))["job_id"] == job
        assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
        assert ok(api.get(url)) == info
        with db.connect() as conn:
            assert conn.scalars(select(PipelineRun.source_artifact_id)).all() == [first]
            assert conn.scalar(select(AICall.state).where(AICall.job_id == job)) == "SUCCESS"
        assert not MediaPaths(migrated.media_dir).resolve_rel(info["account_id"], f"src/{job}.mp4").exists()
        assert source_bytes(db, migrated, first) == data


def test_new_source_wins_while_other_worker_is_probing(studio, migrated, monkeypatch):
    api, db = studio
    a, _, first = prepare(api, "normal")
    execute(migrated, db, first)
    data = source_bytes(db, migrated, first)
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    b, _, second = submit(api, "racing worker")
    original = whole_review._source
    # Return the snapshot just before the winning transaction committed.
    seen = []

    def competing(*args):
        seen.append(True)
        return None if len(seen) == 1 else original(*args)

    monkeypatch.setattr(whole_review, "_source", competing)
    execute(migrated, db, second)
    assert len(seen) >= 3
    result = ok(api.get(b))
    assert result["phase"] == "MASTER" and result["counts"] == dict(create=1, status=1, content=1)
    assert result["review"]["item_id"] != ok(api.get(a))["review"]["item_id"]
    with db.connect() as conn:
        assert conn.scalars(select(Artifact.id).where(Artifact.artifact_class == "SOURCE_LOCAL")).all() == [first]
        assert conn.scalar(select(Job.result).where(Job.id == second))["source_id"] == first
    assert source_bytes(db, migrated, first) == data


def test_cancel_after_create_before_ack_cannot_commit_or_retry(studio, migrated, monkeypatch):
    api, db = studio
    url, request, job = prepare(api, "normal")
    create = muse.MuseVideo.create

    def cancel(*args):
        operation = create(*args)
        assert JobQueue(db).cancel(job)
        return operation

    monkeypatch.setattr(muse.MuseVideo, "create", cancel)
    execute(migrated, db, job)
    info = ok(api.get(url))
    assert info["state"] == "CANCELLED" and not info["operation_id"] and not info["review"]
    assert info["counts"] == dict(create=1, status=0, content=0)
    assert ok(api.post(url+"/run", headers=UI, json=request))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == info
