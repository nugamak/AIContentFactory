"""Only closed offline deliveries may shed their verified scratch copies."""
import os
from datetime import timedelta
from hashlib import sha256

import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, Job
from factory.backend.jobs import queue
from factory.backend.pipeline import maintenance, studio_scratch
from test_studio_muse import UI, execute, ok, prepare, studio
from test_studio_muse_local_probe import interrupt_stage
from test_studio_muse_source import finish
from test_studio_server_model import ORIGIN
from test_studio_server_outcomes import start


def _later(monkeypatch, settings):
    now = utcnow() + timedelta(seconds=settings.lease_ttl_s + 30)
    monkeypatch.setattr(studio_scratch, "utcnow", lambda: now)


def test_receipt_without_source_survives_then_ready_can_be_reopened(studio, migrated, monkeypatch):
    api, db = studio
    url, pin, job = start(api, ORIGIN)
    with monkeypatch.context() as patch:
        # Ensure the resumed worker gets a different progress directory, even on a fast host.
        patch.setattr(queue, "new_ulid", lambda: "00000000" + new_ulid()[8:])
        source, pending = interrupt_stage(monkeypatch, migrated, db, job)
    attempt = pending["delivery_attempt"]
    folder = migrated.temp_dir / job / attempt[:8]
    received = folder / f"received-{attempt[8:]}.mp4"
    duplicate = folder / "signal.mp4"
    data = received.read_bytes()
    assert not source.exists()
    with db.connect() as conn:
        assert conn.scalar(select(AICall.state).where(AICall.job_id == job)) == "SUCCESS"
    with monkeypatch.context() as patch:
        _later(patch, migrated)
        assert maintenance.sweep_attempt_dirs(migrated, db) == 0
        assert received.read_bytes() == duplicate.read_bytes() == data
    execute(migrated, db, job)
    assert source.read_bytes() == data
    ready = finish(api, db, migrated, url, job)
    untouched = [folder / n for n in ("received-other.mp4", "received-0000000000000000.mp4", "user.mp4")]
    for other in untouched:
        other.write_bytes(data)
    maintenance.sweep_attempt_dirs(migrated, db)
    assert duplicate.exists() and received.exists()  # grace after completion
    _later(monkeypatch, migrated)
    # Even a complete, old, byte-identical pair must survive without handle disposition.
    with monkeypatch.context() as patch:
        if os.name == "nt":
            patch.setattr(studio_scratch, "_HANDLE_DISPOSITION", False)
        patch.setattr(studio_scratch, "_plain", lambda *a, **kw: pytest.fail("inspected Studio path"))
        patch.setattr(studio_scratch, "_matches", lambda *a: pytest.fail("hashed Studio file"))
        assert maintenance.sweep_attempt_dirs(migrated, db) == 0
        assert received.read_bytes() == duplicate.read_bytes() == data
    if os.name == "nt":
        assert maintenance.sweep_attempt_dirs(migrated, db) >= 1
        assert not received.exists() and not duplicate.exists()
    assert (folder / "progress.json").is_file() and all(p.read_bytes() == data for p in untouched)
    with monkeypatch.context() as patch:
        hashes = []
        patch.setattr(studio_scratch, "_matches", lambda *args: hashes.append(True))
        assert maintenance.sweep_attempt_dirs(migrated, db) == 0
        assert hashes == []
    if os.name != "nt":
        assert received.read_bytes() == duplicate.read_bytes() == data
    db.dispose()
    assert source.read_bytes() == data and ok(api.get(url)) == ready
    item, master = ready["review"]["item_id"], ready["master"]
    path = f"/api/accounts/gaming/content-items/{item}/approval-renders/{master['id']}"
    assert sha256(api.get(path).content).hexdigest() == master["sha256"]
    assert api.get(path.replace("gaming", "food")).status_code == 404
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == ready


@pytest.mark.skipif(os.name != "nt", reason="Windows handle disposition")
def test_muse_sweep_requires_the_same_pins_and_bytes_at_disposition(studio, migrated, monkeypatch):
    api, db = studio
    url, _, job = prepare(api, "normal")
    execute(migrated, db, job)
    ready = finish(api, db, migrated, url, job)
    _later(monkeypatch, migrated)
    received, = (migrated.temp_dir / job).glob("*/received-*.mp4")
    duplicate = received.with_name("signal.mp4")
    with db.connect() as conn:
        row = conn.execute(select(Job.__table__).where(Job.id == job)).one()
        master = conn.execute(select(Artifact.__table__).where(Artifact.id == ready["master"]["id"])).one()
    account = migrated.media_dir / row.account_id
    source = account / "src" / f"{job}.mp4"
    data = source.read_bytes()
    output = account / master.rel_path

    def change(table, key, **values):
        with write_transaction(db) as conn:
            conn.execute(update(table).where(table.id == key).values(**values))

    def preserved():
        maintenance.sweep_attempt_dirs(migrated, db)
        assert duplicate.read_bytes() == received.read_bytes() == data

    for changes in (dict(state="CANCELLED"), dict(state="FAILED"), dict(lease_owner=job),
                    dict(result=dict(row.result, source_id=master.id)),
                    dict(payload=dict(row.payload, slug="food")),
                    dict(result=dict(row.result, delivery_attempt="stale")),
                    dict(result=dict(row.result, local_probe={})),
                    dict(result=dict(row.result, master=dict(id=job, sha256=master.sha256)))):
        change(Job, job, **changes)
        preserved()
        change(Job, job, **{k: getattr(row, k) for k in changes})
    change(Artifact, job, rights_version=2)
    preserved()
    change(Artifact, job, rights_version=1)
    change(Artifact, master.id, rel_path="runs/wrong/master.mp4")
    preserved()
    change(Artifact, master.id, rel_path=master.rel_path)
    for path in (source, output):
        saved = path.read_bytes()
        path.write_bytes(saved[:-1] + bytes([saved[-1] ^ 1]))
        preserved()
        path.write_bytes(saved)
    marker = duplicate.with_name("progress.json")
    saved = marker.read_bytes()
    marker.write_bytes(saved.replace(job.encode(), b"0"*26))
    preserved()
    marker.write_bytes(saved)
    # Simulate a change during the read-only validation, before the final write fence.
    real_match = studio_scratch._matches
    for event in ("grant", "replace"):
        attempted = []

        def race(stream, digest):
            valid = real_match(stream, digest)
            if digest == master.sha256:
                attempted.append(event)
                if event == "grant":
                    change(Artifact, job, rights_version=2)
                else:
                    other = received.with_suffix(".new")
                    other.write_bytes(data)
                    os.replace(other, received)
            return valid

        with monkeypatch.context() as patch:
            patch.setattr(studio_scratch, "_matches", race)
            preserved()
            assert attempted == [event]
        change(Artifact, job, rights_version=1)
    linked = received.with_suffix(".linked")
    linked.hardlink_to(received)
    preserved()
    linked.unlink()
    with received.open("rb"):  # sharing violation on the second candidate
        preserved()
    duplicate.write_bytes(data[:48])
    received.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    maintenance.sweep_attempt_dirs(migrated, db)
    assert duplicate.exists() and received.exists()
    duplicate.write_bytes(data)
    received.write_bytes(data)
    future = studio_scratch.utcnow().timestamp()
    os.utime(duplicate, (future, future))
    maintenance.sweep_attempt_dirs(migrated, db)
    assert not received.exists() and duplicate.read_bytes() == data
    assert ok(api.get(url)) == ready


def test_sweep_skips_redirected_attempt(tmp_path):
    child = tmp_path / "elsewhere"
    child.mkdir()
    (child / "signal.mp4").write_bytes(b"untouched")
    linked = tmp_path / "alias"
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(child), str(linked))
    else:
        linked.symlink_to(child, target_is_directory=True)
    try:
        assert not maintenance._attempt_directory(linked)
        with pytest.raises(ValueError, match="redirected"):
            studio_scratch._plain(tmp_path, linked / "signal.mp4")
        assert (child / "signal.mp4").read_bytes() == b"untouched"
    finally:
        if os.name == "nt":
            linked.rmdir()
        else:
            linked.unlink()


@pytest.mark.skipif(os.name != "nt", reason="Windows handle sharing")
def test_windows_holds_the_same_bytes_through_disposition(tmp_path):
    from contextlib import ExitStack

    for disposable in (False, True):
        sample = tmp_path / f"{disposable}.mp4"
        sample.write_bytes(b"old")
        with ExitStack() as stack:
            stream = studio_scratch._hold(stack, sample, sample.lstat(), disposable=disposable)
            assert studio_scratch._matches(stream, sha256(b"old").hexdigest())
            with pytest.raises(PermissionError):
                sample.write_bytes(b"new")
        assert sample.read_bytes() == b"old"
