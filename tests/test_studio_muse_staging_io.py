"""Source staging after a committed Studio delivery, separate from the render disk guard."""
import errno
from hashlib import sha256

import pytest
from sqlalchemy import select

from factory.backend.creative import muse
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue
from factory.backend.services import studio_muse, whole_review
from test_muse_delivery import signal
from test_studio_muse import UI, execute, ok, studio
from test_studio_muse_failure import ledger
from test_studio_muse_recheck import expire
from test_studio_server_model import ORIGIN
from test_studio_server_outcomes import start


@pytest.mark.parametrize("event", ["space", "sharing", "manual", "twice", "cancel", "denied", "changed", "timeout"])
def test_staging_io_is_local_and_bounded(studio, migrated, signal, monkeypatch, event):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    if event == "manual":
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 503, "15")])
        pin = {k: payload[k] for k in ("sha256", "confirmed")}
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    else:
        url, pin, job = start(api, ORIGIN)
    counts = dict(create=1, status=2 if event == "manual" else 1, content=1)
    move, attempts = whole_review.move_no_overwrite, []

    def fail_move(tmp, destination):
        assert tmp.read_bytes() == data and destination.stem == job
        attempts.append(destination)
        if len(attempts) > 1 and event != "twice":
            return move(tmp, destination)
        if event == "timeout":
            raise TimeoutError("private location")
        if event in ("sharing", "denied"):
            error = PermissionError(errno.EACCES, "private location", str(tmp))
            error.winerror = 32 if event == "sharing" else 5
            raise error
        raise OSError(errno.ENOSPC, "private location", str(tmp))

    monkeypatch.setattr(whole_review, "move_no_overwrite", fail_move)
    execute(migrated, db, job)
    db.dispose()
    first = ok(api.get(url))
    assert first["counts"] == counts and not first["review"] and not first["recheck"]
    assert first["state"] == ("FAILED" if event == "denied" else "RETRY_SCHEDULED")
    call = ledger(db, job)
    assert call.state == "SUCCESS" and call.output_sha256 == sha256(data).hexdigest()
    with db.connect() as conn:
        saved, error = conn.execute(select(Job.result, Job.last_error).where(Job.id == job)).one()
        assert not conn.scalar(select(Artifact.id)) and not conn.scalar(select(PipelineRun.id))
    assert saved["delivery_attempt"] and not saved["probe_retry"]
    assert len(attempts) == 1 and not attempts[0].exists()
    assert "private location" not in error and ".tmp" not in error
    assert not list(attempts[0].parent.glob(".whole-*.tmp"))
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    if event == "manual":
        assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    if event == "changed":
        attempt = saved["delivery_attempt"]
        tmp = migrated.temp_dir / job / attempt[:8] / f"received-{attempt[8:]}.mp4"
        tmp.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    if event == "cancel":
        assert JobQueue(db).cancel(job)
    monkeypatch.setattr(studio_muse, "_provider", lambda *_: pytest.fail("unexpected provider access"))
    if event not in ("denied", "cancel"):
        execute(migrated, db, job)
    db.dispose()
    view = ok(api.get(url))
    assert view["counts"] == counts and ledger(db, job) == call
    assert view["operation_id"] == first["operation_id"] and not view["recheck"]
    assert api.get(url.replace("gaming", "food")).status_code == 404
    if event in ("space", "sharing", "manual", "timeout"):
        assert len(attempts) == 2 and attempts[0].read_bytes() == data
        assert view["phase"] == "MASTER" and view["source_sha256"] == call.output_sha256
    else:
        assert view["state"] == ("CANCELLED" if event == "cancel" else "FAILED")
        assert not view["review"] and not attempts[0].exists()
        assert len(attempts) == (2 if event == "twice" else 1)
        with db.connect() as conn:
            assert not conn.scalar(select(Artifact.id)) and not conn.scalar(select(PipelineRun.id))
            if event == "twice":
                assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: MUSE_STAGE_NO_SPACE"
        assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409


@pytest.mark.parametrize("held", ["resume", "probe", "commit"])
def test_locked_source_recheck_keeps_paths_out_of_queue(studio, migrated, signal, monkeypatch, held):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    url, _, job = start(api, ORIGIN)
    actual_hash, checks = whole_review.sha256_file, []

    def locked(path):
        assert path.stem == job and path.read_bytes() == data
        checks.append(path)
        # Reproduce a file held across retries, or first locked at either later check.
        if held == "resume" or len(checks) == (2 if held == "probe" else 3):
            error = PermissionError(errno.EACCES, "private location", str(path))
            error.winerror = 32
            raise error
        return actual_hash(path)

    monkeypatch.setattr(whole_review, "sha256_file", locked)
    execute(migrated, db, job)
    if held == "resume":
        assert ok(api.get(url))["state"] == "RETRY_SCHEDULED"
        monkeypatch.setattr(studio_muse, "_provider", lambda *_: pytest.fail("unexpected provider access"))
        execute(migrated, db, job)
    view = ok(api.get(url))
    assert view["state"] == "FAILED" and not view["review"]
    assert view["counts"] == dict(create=1, status=1, content=1)
    assert len(checks) == (3 if held == "commit" else 2)
    assert ledger(db, job).state == "SUCCESS"
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id)) and not conn.scalar(select(PipelineRun.id))
        assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: MUSE_LOCAL_IO"
