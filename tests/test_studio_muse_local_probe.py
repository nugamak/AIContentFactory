"""Local admission of an already checked offline video must never dispatch again."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import select, update

from factory.backend.core import ffmpeg
from factory.backend.core.process import current_identity
from factory.backend.creative import muse
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, AuditLog, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_muse, whole_review
from factory.backend.workers.context import JobContext
from factory.backend.workers.recovery import remove_orphan_tmp_files
from test_muse_delivery import signal
from test_studio_muse import UI, execute, ok, studio
from test_studio_muse_failure import ledger
from test_studio_muse_recheck import expire
from test_studio_server_model import ORIGIN
from test_studio_server_outcomes import start


def local_timeout(monkeypatch, signal, *, always=False, interrupt=None):
    """Keep the original receiver and FFmpeg. Fail only the secondary stream summary."""
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    original, probes = ffmpeg.run, []

    def run(tool, args, **kwargs):
        if "-show_streams" in args and Path(args[-1]).parent.name == "src":
            path = Path(args[-1])
            assert path.read_bytes() == data
            probes.append(path)
            if always or len(probes) == 1:
                if interrupt:
                    interrupt(path)
                return ffmpeg.RunResult(ffmpeg.TIMEOUT_RC, "", "timeout on local admission")
        return original(tool, args, **kwargs)

    monkeypatch.setattr(ffmpeg, "run", run)
    return probes


@pytest.mark.parametrize("manual", [False, True])
def test_local_probe_recovers_the_original_download(studio, migrated, signal, monkeypatch, manual):
    api, db = studio
    if manual:
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 503, "15")])
        pin = {k: payload[k] for k in ("sha256", "confirmed")}
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    else:
        url, pin, job = start(api, ORIGIN)
    probes = local_timeout(monkeypatch, signal)
    execute(migrated, db, job)
    db.dispose()
    view = ok(api.get(url))
    assert view["phase"] == "MASTER", view
    assert len(probes) == 2 and probes[0] == probes[1]
    assert view["counts"] == dict(create=1, status=2 if manual else 1, content=1)
    assert view["source_sha256"] == sha256(signal[1].read_bytes()).hexdigest()
    call = ledger(db, job)
    assert call.state == "SUCCESS" and call.output_sha256 == view["source_sha256"]
    assert call.provider_meta["id"] == view["operation_id"] and not view["recheck"]
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert api.get(url.replace("gaming", "food")).status_code == 404
    with db.connect() as conn:
        assert conn.scalars(select(Artifact.id)).all() == [job]
        assert len(conn.scalars(select(Job.id).where(Job.stage == "s2.approval_render")).all()) == 1


@pytest.mark.parametrize("event", ["timeout", "cancel", "different", "missing", "link", "redirect"])
def test_local_probe_stops_safely(studio, migrated, signal, monkeypatch, event):
    api, db = studio
    url, pin, job = start(api, ORIGIN)

    def interrupt(path):
        if event == "cancel":
            assert JobQueue(db).cancel(job)
        if event == "different":
            data = path.read_bytes()
            path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        if event == "missing":
            path.rename(path.with_suffix(".moved"))
        if event == "link":
            with write_transaction(db) as conn:
                state = conn.scalar(select(Job.result).where(Job.id == job))
                conn.execute(update(Job).where(Job.id == job).values(result=dict(state, source_id="0"*26)))
        if event == "redirect":
            # Simulate a changed path resolution without requiring symlink privileges on Windows.
            paths = studio_muse.MediaPaths
            resolve = paths.resolve_rel
            other = path.with_name("another.mp4")
            other.write_bytes(path.read_bytes())

            def redirect(self, account, rel):
                result = resolve(self, account, rel)
                return other if result == path else result

            monkeypatch.setattr(paths, "resolve_rel", redirect)

    probes = local_timeout(monkeypatch, signal, always=True, interrupt=interrupt)
    execute(migrated, db, job)
    db.dispose()
    view = ok(api.get(url))
    assert len(probes) == (2 if event == "timeout" else 1)
    assert view["state"] == ("CANCELLED" if event == "cancel" else "FAILED")
    assert view["counts"] == dict(create=1, status=1, content=1)
    assert not any(view[k] for k in ("master", "review", "source_sha256", "recheck"))
    assert view.get("blocking_reason") not in ("MEDIA_INVALID", "PROVIDER_REJECTED")
    if event == "timeout":
        assert ledger(db, job).state == "SUCCESS"
        with db.connect() as conn:
            assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: WHOLE_SOURCE_PROBE_TIMEOUT"
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == view
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
    if event == "different":
        assert probes[0].read_bytes() != signal[1].read_bytes()
    if event == "missing":
        assert not probes[0].exists()


@pytest.mark.parametrize("change", ["none", "manual", "second", "operation", "receipt", "call", "removed", "file"])
def test_reclaim_does_not_repeat_received_content(studio, migrated, signal, monkeypatch, change):
    api, db = studio
    if change == "manual":
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 429, "15")])
        pin = {k: payload[k] for k in ("sha256", "confirmed")}
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    else:
        url, pin, job = start(api, ORIGIN)
    queue, owner = JobQueue(db), "P" * 26
    lease = queue.lease(owner, ResourceClass.CPU, job_id=job)
    queue.start(lease)

    def interrupt(path):
        if len(probes) == (2 if change == "second" else 1):
            assert queue.reclaim_owned_by(owner, reason="lost during local probe") == [job]

    probes = local_timeout(monkeypatch, signal, always=change == "second", interrupt=interrupt)
    with pytest.raises(LeaseLost):
        studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
    db.dispose()
    before = ok(api.get(url))
    assert before["state"] == "RETRY_SCHEDULED" and not before["review"]
    assert before["counts"] == dict(create=1, status=2 if change == "manual" else 1, content=1)
    assert ledger(db, job).output_sha256 == sha256(signal[1].read_bytes()).hexdigest()
    with write_transaction(db) as conn:
        state = conn.scalar(select(Job.result).where(Job.id == job))
        if change == "removed":
            conn.execute(update(Job).where(Job.id == job).values(result=None))
        if change == "operation":
            conn.execute(update(AICall).where(AICall.job_id == job).values(provider_meta={"id": "video_other"}))
        if change == "call":
            conn.execute(update(AICall).where(AICall.job_id == job).values(output_sha256="f"*64))
        if change == "receipt":
            conn.execute(update(Job).where(Job.id == job).values(result=dict(state, local_probe={})))
    if change == "file":
        probes[0].write_bytes(b"other")
    execute(migrated, db, job)
    with db.connect() as conn:
        events = conn.scalars(select(AuditLog.action).where(AuditLog.entity_type == "muse_mock",
                              AuditLog.entity_id == job)).all()
        assert sorted(events) == ["content", "create"] + ["status"] * before["counts"]["status"]
        row = conn.execute(select(Job.state, Job.result).where(Job.id == job)).one()
        assert bool(conn.scalar(select(Artifact.id))) == (change in ("none", "manual"))
    assert len(probes) == (2 if change in ("none", "manual", "second") else 1)
    if change in ("none", "manual"):
        view = ok(api.get(url))
        assert view["phase"] == "MASTER" and view["operation_id"] == before["operation_id"]
        assert not view["recheck"] and view["counts"] == before["counts"]
        assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    else:
        assert row.state == "FAILED" and not (row.result or {}).get("review")


def lose_lease(db, job):
    with db.connect() as conn:
        owner = conn.scalar(select(Job.lease_owner).where(Job.id == job))
    assert owner and JobQueue(db).reclaim_owned_by(owner, reason="lost during staging") == [job]


def interrupt_stage(monkeypatch, migrated, db, job, *, early=True, cancel=False):
    stage = whole_review._stage_file

    def stop(*args):
        if not early:
            stage(*args)
        if cancel:
            assert JobQueue(db).cancel(job)
        else:
            lose_lease(db, job)
        raise LeaseLost("lost around source staging")

    with monkeypatch.context() as patch:
        patch.setattr(whole_review, "_stage_file", stop)
        execute(migrated, db, job)
    db.dispose()
    with db.connect() as conn:
        account, state = conn.execute(select(Job.account_id, Job.result).where(Job.id == job)).one()
    return migrated.media_dir / account / "src" / f"{job}.mp4", state


@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize("event", ["normal", "manual", "replace", "cancel", "second"])
def test_lease_loss_at_source_staging(studio, migrated, signal, monkeypatch, event, early):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    if event == "manual":
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 503, "15")])
        pin = {k: payload[k] for k in ("sha256", "confirmed")}
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    else:
        url, pin, job = start(api, ORIGIN)
    own, state = interrupt_stage(monkeypatch, migrated, db, job, early=early, cancel=event == "cancel")
    before = ok(api.get(url))
    assert before["counts"] == dict(create=1, status=2 if event == "manual" else 1, content=1)
    assert not before["review"] and own.exists() != early
    assert before["state"] == ("CANCELLED" if event == "cancel" else "RETRY_SCHEDULED")
    call = ledger(db, job)
    assert call.state == "SUCCESS" and call.output_sha256 == sha256(data).hexdigest()
    attempt = state["delivery_attempt"]
    received = migrated.temp_dir / job / attempt[:8] / f"received-{attempt[8:]}.mp4"
    assert received.read_bytes() == data
    if event == "replace":
        path = received if early else own
        path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    if not early:
        received.rename(received.with_suffix(".unused"))
    else:
        received.with_suffix(".tmp").write_bytes(b"partial")
        assert remove_orphan_tmp_files(migrated, db) >= 1 and received.exists()

    probe, probed = whole_review._probe_source, []

    def probe_once(tools, path):
        probed.append(path)
        if event == "second":
            lose_lease(db, job)
        return probe(tools, path)

    monkeypatch.setattr(whole_review, "_probe_source", probe_once)
    if event != "cancel":
        execute(migrated, db, job)
    if event == "second":
        assert ok(api.get(url))["state"] == "RETRY_SCHEDULED"
        execute(migrated, db, job)
    db.dispose()
    view = ok(api.get(url))
    assert view["counts"] == before["counts"] and ledger(db, job) == call
    assert view["operation_id"] == before["operation_id"] and not view["recheck"]
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert api.get(url.replace("gaming", "food")).status_code == 404
    if event == "manual":
        assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    assert ok(api.get(url)) == view
    if event in ("normal", "manual"):
        assert probed == [own] and own.read_bytes() == data
        assert view["phase"] == "MASTER" and view["source_sha256"] == call.output_sha256
    else:
        assert len(probed) == (1 if event == "second" else 0)
        assert view["state"] == ("CANCELLED" if event == "cancel" else "FAILED")
        assert not view["review"] and not view["master"]
        if event == "replace":
            assert path.read_bytes() != data and own.exists() != early
        with db.connect() as conn:
            assert not conn.scalar(select(Artifact.id)) and not conn.scalar(select(PipelineRun.id))
            assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))


@pytest.mark.parametrize("change", ["missing", "link", "occupied", "foreign"])
def test_restage_only_the_bound_attempt(studio, migrated, signal, monkeypatch, change):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    url, _, job = start(api, ORIGIN)
    own, state = interrupt_stage(monkeypatch, migrated, db, job)
    attempt = state["delivery_attempt"]
    received = migrated.temp_dir / job / attempt[:8] / f"received-{attempt[8:]}.mp4"
    if change == "missing":
        received.rename(received.with_name("received-other.mp4"))
    if change == "link":
        with write_transaction(db) as conn:
            conn.execute(update(Job).where(Job.id == job).values(result=dict(state, delivery_attempt="0"*24)))
    if change == "occupied":
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_bytes(b"x" * len(data))
    if change == "foreign":
        # Identical bytes elsewhere are not evidence of this delivery.
        foreign = migrated.temp_dir / ("A"*26) / received.parent.name / received.name
        foreign.parent.mkdir(parents=True)
        received.rename(foreign)
        directory = studio_muse.progress.attempt_dir
        monkeypatch.setattr(studio_muse.progress, "attempt_dir",
                            lambda s, j, t: foreign.parent if t == attempt else directory(s, j, t))
    execute(migrated, db, job)
    view = ok(api.get(url))
    assert view["state"] == "FAILED" and not view["review"] and not view["recheck"]
    assert view["counts"] == dict(create=1, status=1, content=1)
    if change == "occupied":
        assert own.read_bytes() == b"x" * len(data)
    else:
        assert not own.exists()
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id)) and not conn.scalar(select(PipelineRun.id))


@pytest.mark.parametrize("revoked", [False, True])
def test_source_wins_during_recovery_read(studio, migrated, signal, monkeypatch, revoked):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    url, _, job = start(api, ORIGIN)
    own, _ = interrupt_stage(monkeypatch, migrated, db, job)
    first_url, _, first = start(api, None)
    read, accepted = studio_muse._received_bytes, []

    def competing(ctx, attempt, receipt):
        source = read(ctx, attempt, receipt)
        if ctx.lease.job_id == job:
            assert source == data and not accepted
            execute(migrated, db, first)
            accepted.append(ok(api.get(first_url)))
            if revoked:
                with write_transaction(db) as conn:
                    conn.execute(update(Artifact).where(Artifact.id == first).values(rights_version=2))
        return source

    monkeypatch.setattr(studio_muse, "_received_bytes", competing)
    execute(migrated, db, job)
    db.dispose()
    view = ok(api.get(url))
    assert len(accepted) == 1 and accepted[0]["phase"] == "MASTER"
    assert accepted[0]["counts"] == view["counts"] == dict(create=1, status=1, content=1)
    assert not own.exists() and own.with_name(f"{first}.mp4").read_bytes() == data
    if revoked:
        assert view.get("blocking_reason") == "SOURCE_CONFLICT" and not view["review"]
    else:
        assert view["phase"] == "MASTER" and view["review"]["item_id"] != accepted[0]["review"]["item_id"]
        assert ok(api.get(first_url)) == accepted[0]
    with db.connect() as conn:
        assert conn.execute(select(Artifact.id, Artifact.rights_version)).all() == [(first, 2 if revoked else 1)]
        assert conn.scalars(select(PipelineRun.source_artifact_id)).all() == [first] * (1 if revoked else 2)


@pytest.mark.parametrize("event", ["prior", "rights", "winner"])
def test_lease_loss_with_an_existing_source(studio, migrated, signal, monkeypatch, event):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    if event != "winner":
        first_url, _, first = start(api, None)
        execute(migrated, db, first)
        assert ok(api.get(first_url))["phase"] == "MASTER"
    url, _, job = start(api, ORIGIN)
    own, state = interrupt_stage(monkeypatch, migrated, db, job)
    if event == "winner":
        first_url, _, first = start(api, None)
        execute(migrated, db, first)
        earlier = ok(api.get(first_url))
        assert earlier["phase"] == "MASTER"
    else:
        assert "delivery_attempt" not in state and state["source_id"] == first
        prior = own.with_name(f"{first}.mp4")
        if event == "prior":
            prior.rename(prior.with_suffix(".missing"))
        else:
            with write_transaction(db) as conn:
                conn.execute(update(Artifact).where(Artifact.id == first).values(rights_version=2))
    execute(migrated, db, job)
    view = ok(api.get(url))
    assert not own.exists() and view["counts"] == dict(create=1, status=1, content=1)
    with db.connect() as conn:
        assert conn.execute(select(Artifact.id, Artifact.rights_version)).all() == [
            (first, 2 if event == "rights" else 1)]
        assert conn.scalars(select(PipelineRun.source_artifact_id)).all() == [first] * (2 if event == "winner" else 1)
    if event == "winner":
        assert view["phase"] == "MASTER" and view["review"]["item_id"] != earlier["review"]["item_id"]
        assert ok(api.get(first_url)) == earlier
    else:
        assert view.get("blocking_reason") == "SOURCE_CONFLICT" and not view["review"]
        assert prior.exists() == (event == "rights")


def test_source_replaced_while_waiting_for_the_review_write(studio, migrated, signal, monkeypatch):
    api, db = studio
    url, _, job = start(api, ORIGIN)
    probes = local_timeout(monkeypatch, signal)
    swapped = []

    @contextmanager
    def delayed_write(engine):
        # Model a same-size replacement becoming visible as the final writer
        # acquires the lock. No timing assumptions or sleeping in CI.
        with write_transaction(engine) as conn:
            if len(probes) == 2 and not swapped:
                path = probes[-1]
                data = path.read_bytes()
                other = path.with_suffix(".other")
                other.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
                other.replace(path)
                swapped.append(path)
            yield conn

    monkeypatch.setattr(studio_muse, "write_transaction", delayed_write)
    execute(migrated, db, job)
    view = ok(api.get(url))
    assert swapped == [probes[-1]] and view["counts"] == dict(create=1, status=1, content=1)
    assert view.get("blocking_reason") == "SOURCE_CONFLICT" and not view["review"]
    assert ledger(db, job).output_sha256 == sha256(signal[1].read_bytes()).hexdigest()
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id)) and not conn.scalar(select(PipelineRun.id))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))


@pytest.mark.parametrize("event", ["stable", "rights", "winner"])
def test_existing_source_requires_unchanged_grant(studio, migrated, signal, monkeypatch, event):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    first_url, _, first = start(api, None)
    execute(migrated, db, first)
    prior = ok(api.get(first_url))
    assert prior["phase"] == "MASTER"
    url, _, job = start(api, ORIGIN)

    if event == "winner":
        # A concurrent import with these bytes commits during our first probe.
        original = whole_review._source
        monkeypatch.setattr(whole_review, "_source", lambda *args: original(*args) if probes else None)

    def interrupt(path):
        if event == "rights":
            with write_transaction(db) as conn:
                conn.execute(update(Artifact).where(Artifact.id == first).values(rights_version=2))

    probes = local_timeout(monkeypatch, signal, interrupt=interrupt)
    execute(migrated, db, job)
    view = ok(api.get(url))
    assert view["counts"] == dict(create=1, status=1, content=1)
    assert probes[-1].stem == first and probes[-1].read_bytes() == data
    if event == "winner":
        assert probes[0].stem == job and probes[0].read_bytes() == data
    changed = event == "rights"
    with db.connect() as conn:
        assert conn.scalars(select(Artifact.id)).all() == [first]
        assert conn.scalars(select(PipelineRun.source_artifact_id)).all() == [first] * (1 if changed else 2)
    if changed:
        assert len(probes) == 1 and view.get("blocking_reason") == "SOURCE_CONFLICT"
    else:
        assert len(probes) == 2 and view["phase"] == "MASTER"
        assert view["review"]["item_id"] != prior["review"]["item_id"] and ok(api.get(first_url)) == prior
