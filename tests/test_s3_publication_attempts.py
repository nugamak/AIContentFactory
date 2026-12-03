"""Real file hashes, database and queue leases; the booking and remote acceptance are synthetic."""
import multiprocessing
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier

import pytest
from alembic import command
from sqlalchemy import func, select, update

from factory.backend.core.ids import canonical_json, hash_payload, new_ulid, sha256_hex, utcnow
from factory.backend.database.base import make_engine
from factory.backend.database.migrate import alembic_config, backup_sqlite, current_revision
from factory.backend.database.models import PublicationAttempt, QuotaLedgerEntry
from factory.backend.discovery.quota import Ticket
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue, JobSpec, LeaseLost
from factory.backend.jobs.states import InvalidTransition, JobState, ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services import publication_attempts as attempts
from factory.backend.services import youtube_channels
from factory.backend.workers.recovery import recover
from master_helpers import UI, file_of, flip
from test_s3_local_publications import A, B, scenario
from test_s3_publication_readiness import approved, media, prepare_env, s2, set_rights


VIDEO = {"snippet": {"title": "Тест", "description": "Private fixture"}, "status": {"privacyStatus": "private"}}


@pytest.fixture
def prepared(s2, scenario):
    api, path, args = scenario
    response = api.put(path, headers=UI, json=args)
    assert response.status_code == 200, response.text
    receipt = response.json()
    grant = attempts.UploadGrant(s2.account, receipt["connection_id"], A, frozenset({attempts.UPLOAD_SCOPE}), "FIXTURE")
    return receipt, grant


def leased(queue, receipt, grant, **changes):
    payload = {"publication_id": receipt["id"], "generation": receipt["generation"],
               "channel_id": grant.channel_id, "connection_id": grant.connection_id, "video": VIDEO, **changes}
    job = queue.enqueue(JobSpec(stage=attempts.STAGE, resource_class=ResourceClass.PUB, payload=payload,
                                account_id=grant.account_id))
    lease = queue.lease("fixture-worker", ResourceClass.PUB)
    assert lease and lease.job_id == job.job_id
    queue.start(lease)
    return lease


def book_fixture(account):
    def reserve(conn, operation):
        assert operation == "videos.insert"
        ticket = Ticket(new_ulid(), operation)
        conn.execute(QuotaLedgerEntry.__table__.insert().values(
            id=ticket.id, provider="YOUTUBE", bucket="VIDEO_UPLOADS", operation=operation, units=1,
            quota_day="2026-01-01", account_id=account, credential="FIXTURE", cost_source="test", outcome="RESERVED"))
        return ticket
    return reserve


def counts(engine):
    with engine.connect() as conn:
        return tuple(conn.scalar(select(func.count()).select_from(t)) for t in (PublicationAttempt, QuotaLedgerEntry))


def crash_worker(db_url, root, lease, grant, where):
    def reserved(conn, operation):
        ticket = book_fixture(grant.account_id)(conn, operation)
        if where == "before_commit":
            os._exit(71)
        return ticket

    attempts.claim_submission(make_engine(db_url), MediaPaths(root), lease.job_id, lease.token, grant, reserve_in=reserved)
    os._exit(72)


@pytest.mark.parametrize(("where", "exit_code"), [("before_commit", 71), ("after_commit", 72)])
def test_process_exit_preserves_exactly_the_committed_boundary(s2, prepared, where, exit_code):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    before = counts(s2.engine)
    worker = multiprocessing.get_context("spawn").Process(
        target=crash_worker, args=(s2.settings.db_url, s2.paths.root, lease, grant, where))
    worker.start()
    try:
        worker.join(30)
        assert worker.exitcode == exit_code
    finally:
        if worker.is_alive():
            worker.terminate()
            worker.join(10)
        worker.close()
    assert queue.release_owned_by(lease.worker_uuid, reason="fixture worker stopped") == [lease.job_id]
    delta = int(where == "after_commit")
    assert counts(s2.engine) == (before[0] + delta, before[1] + delta)
    state = attempts.recover_interrupted(s2.engine, s2.account, receipt["id"])
    assert state == ("PUBLISH_STATUS_UNKNOWN" if delta else None)
    next_lease = queue.lease("restart", ResourceClass.PUB)
    if delta:
        assert next_lease is None and queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
        with pytest.raises(InvalidTransition):
            queue.requeue(lease.job_id)
    else:
        assert next_lease and next_lease.job_id == lease.job_id
        queue.start(next_lease)
        assert attempts.claim_submission(s2.engine, s2.paths, next_lease.job_id, next_lease.token, grant,
                                         reserve_in=book_fixture(s2.account)).publication_id == receipt["id"]
    assert counts(s2.engine) == (before[0] + 1, before[1] + 1)


def test_online_backup_recovers_only_the_submission_evidence_present_at_backup_time(s2, prepared, tmp_path):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    backups = tmp_path / "backups"
    before = backup_sqlite(s2.settings.db_path, backups, "before-claim")
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                      reserve_in=book_fixture(s2.account))
    uncertain = backup_sqlite(s2.settings.db_path, backups, "after-claim")
    video_id = "12345678901"
    video = {"kind": "youtube#video", "id": video_id, "snippet": {"channelId": A},
             "status": {"uploadStatus": "uploaded"}}

    def settle(conn, ticket):
        conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id)
                     .values(outcome=ticket.outcome, http_status=ticket.http_status))

    attempts.record_accepted_response(s2.engine, s2.account, receipt["id"], claim.quota_id,
                                      http_status=201, video=video, settle_in=settle)
    accepted = backup_sqlite(s2.settings.db_path, backups, "after-receipt")
    live_job = queue.get(lease.job_id)
    for backup, expected_attempt, expected_quota in (
        (before, None, None),
        (uncertain, ("PUBLISH_STATUS_UNKNOWN", None), "RESERVED"),
        (accepted, ("UPLOAD_ACCEPTED", video_id), "OK"),
    ):
        restored = tmp_path / backup.name
        shutil.copyfile(backup, restored)
        engine = make_engine(f"sqlite:///{restored.as_posix()}")
        try:
            recovered_queue = JobQueue(engine)
            recovered_queue.release_owned_by(lease.worker_uuid, reason="restored fixture")
            with engine.connect() as conn:
                assert conn.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
                assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
                row = conn.execute(select(PublicationAttempt.state, PublicationAttempt.video_id).where(
                    PublicationAttempt.publication_id == receipt["id"],
                    PublicationAttempt.sha256 == receipt["sha256"], PublicationAttempt.quota_id == claim.quota_id))
                assert row.one_or_none() == expected_attempt
                assert conn.scalar(select(QuotaLedgerEntry.outcome).where(
                    QuotaLedgerEntry.id == claim.quota_id, QuotaLedgerEntry.account_id == s2.account)) == expected_quota
            if expected_attempt is not None:
                assert recovered_queue.lease("replacement", ResourceClass.PUB, now=utcnow() + timedelta(days=1)) is None
                job = recovered_queue.get(lease.job_id)
                if expected_quota == "OK":
                    assert job["state"] == "COMPLETED" and job["result"]["video_id"] == video_id
                else:
                    assert job["state"] == "PUBLISH_STATUS_UNKNOWN"
        finally:
            engine.dispose()
    assert queue.get(lease.job_id) == live_job


@pytest.mark.parametrize("accepted_before_crash", [False, True])
def test_replacement_worker_cannot_send_again_after_durable_claim(s2, prepared, accepted_before_crash):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    before = counts(s2.engine)
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                      reserve_in=book_fixture(s2.account))
    quota_id = claim.quota_id
    assert claim.metadata == canonical_json(VIDEO).encode() and claim.channel_id == A
    master_file = s2.paths.resolve_rel(s2.account, claim.master_rel_path)
    assert sha256_hex(master_file.read_bytes()) == claim.master_sha256 == receipt["sha256"]
    assert master_file.stat().st_size == claim.size_bytes
    observed = []
    if accepted_before_crash:
        observed.append("fixture-received")
    with s2.engine.connect() as conn:
        row = conn.execute(select(PublicationAttempt.__table__)).mappings().one()
        assert (row["publication_id"], row["generation"], row["decision_id"]) == (receipt["id"], 1, receipt["decision_id"])
        assert (row["artifact_id"], row["sha256"], row["source_artifact_id"]) == (receipt["artifact_id"], receipt["sha256"], s2.source_id)
        assert (row["channel_id"], row["rights_version"], row["rights_class"], row["quota_id"]) == (A, 1, "OWN", quota_id)
        assert row["size_bytes"] > 0 and row["lease_digest"] == sha256_hex(lease.token) and lease.token not in row.values()
        assert row["package_sha256"] == hash_payload(VIDEO)
    assert attempts.recover_interrupted(s2.engine, "wrong-account", receipt["id"]) is None
    assert attempts.recover_interrupted(s2.engine, s2.account, receipt["id"]) == "SUBMITTING"
    later = utcnow() + timedelta(minutes=10)
    assert queue.reclaim_expired(now=later) == [lease.job_id]
    with pytest.raises(LeaseLost):
        attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    fresh = make_engine(s2.settings.db_url)
    try:
        replacement = JobQueue(fresh).lease("replacement", ResourceClass.PUB, now=later + timedelta(minutes=1))
        assert replacement is None and JobQueue(fresh).get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
        # A separately queued job for the same generation still encounters the original durable claim.
        second = leased(JobQueue(fresh), receipt, grant, video={**VIDEO, "snippet": {"title": "Second", "description": ""}})
        assert attempts.recover_interrupted(fresh, s2.account, receipt["id"]) == "PUBLISH_STATUS_UNKNOWN"
        assert attempts.recover_interrupted(fresh, s2.account, receipt["id"]) == "PUBLISH_STATUS_UNKNOWN"
        with pytest.raises(ReviewError) as exc:
            attempts.claim_submission(fresh, s2.paths, second.job_id, second.token, grant, reserve_in=book_fixture(s2.account))
            observed.append("duplicate")
        assert exc.value.code == "SUBMISSION_ALREADY_CLAIMED"
        assert observed == (["fixture-received"] if accepted_before_crash else [])
        assert counts(fresh) == (before[0] + 1, before[1] + 1)
        with fresh.connect() as conn:
            assert conn.execute(select(QuotaLedgerEntry.outcome, QuotaLedgerEntry.units)
                                .where(QuotaLedgerEntry.id == quota_id)).one() == ("RESERVED", 1)
        with pytest.raises(RuntimeError, match="publication attempts"):
            command.downgrade(alembic_config(s2.settings.db_url), "0011")
        assert current_revision(s2.settings.db_url) == "0012"
    finally:
        fresh.dispose()


def test_failure_between_booking_and_commit_rolls_back_and_allows_one_claim(s2, prepared):
    receipt, grant = prepared
    lease = leased(JobQueue(s2.engine), receipt, grant)
    args = s2.engine, s2.paths, lease.job_id, lease.token, grant
    before = counts(s2.engine)

    def interrupt(conn, operation):
        book_fixture(s2.account)(conn, operation)
        raise RuntimeError("fixture-interrupt-before-commit")

    with pytest.raises(RuntimeError, match="fixture-interrupt-before-commit"):
        attempts.claim_submission(*args, reserve_in=interrupt)
    with pytest.raises(ValueError, match="account-bound"):
        attempts.claim_submission(*args, reserve_in=book_fixture("other-account"))
    with pytest.raises(ValueError, match="account-bound"):
        attempts.claim_submission(*args[:-1], replace(grant, credential="OAUTH"), reserve_in=book_fixture(s2.account))
    assert counts(s2.engine) == before
    gate = Barrier(2, timeout=15)

    def claim(_):
        gate.wait()
        try:
            return attempts.claim_submission(*args, reserve_in=book_fixture(s2.account)).quota_id
        except ReviewError as e:
            return e.code

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(claim, range(2)))
    assert results.count("SUBMISSION_ALREADY_CLAIMED") == 1
    with s2.engine.connect() as conn:
        assert conn.scalar(select(PublicationAttempt.quota_id)) in results
    assert counts(s2.engine) == (before[0] + 1, before[1] + 1)


def test_new_preparation_generation_and_different_job_cannot_repeat_original_attempt(s2, prepared, scenario):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    first = leased(queue, receipt, grant)
    claim = attempts.claim_submission(s2.engine, s2.paths, first.job_id, first.token, grant,
                                      reserve_in=book_fixture(s2.account))
    assert queue.cancel(first.job_id) is False
    assert queue.get(first.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
    api, path, args = scenario
    set_rights(s2, "LICENSED", "Fixture grant", "Fixture record")
    updated = api.put(path, headers=UI, json={**args, "rights_version": 2, "expected_generation": 1})
    assert updated.status_code == 200, updated.text
    assert updated.json()["generation"] == 2 and updated.json()["id"] == receipt["id"]
    second = leased(queue, updated.json(), grant)
    assert second.job_id != first.job_id
    before = counts(s2.engine)
    with pytest.raises(ReviewError) as error:
        attempts.claim_submission(s2.engine, s2.paths, second.job_id, second.token, grant, reserve_in=book_fixture(s2.account))
    assert error.value.code == "SUBMISSION_ALREADY_CLAIMED" and counts(s2.engine) == before
    with s2.engine.connect() as conn:
        row = conn.execute(select(PublicationAttempt.generation, PublicationAttempt.rights_version,
                                  PublicationAttempt.quota_id)).one()
    assert row == (1, 1, claim.quota_id)


def test_late_original_response_atomically_settles_once_without_granting_a_retry(s2, prepared):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    identity = s2.engine, s2.account, receipt["id"], claim.quota_id
    assert attempts.mark_response_unknown(*identity) == "PUBLISH_STATUS_UNKNOWN"
    assert queue.fail(lease, TimeoutError("synthetic response lost")) == JobState.PUBLISH_STATUS_UNKNOWN
    video = {"kind": "youtube#video", "id": "abcdefghijk", "snippet": {"channelId": A},
             "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}}

    def settle(conn, ticket):
        assert (ticket.id, ticket.operation, ticket.http_status, ticket.outcome) == (claim.quota_id, "videos.insert", 201, "OK")
        conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id, QuotaLedgerEntry.outcome == "RESERVED")
                     .values(http_status=ticket.http_status, outcome=ticket.outcome, settled_at=utcnow()))

    def interrupted(conn, ticket):
        settle(conn, ticket)
        raise RuntimeError("fixture-lost-write")

    with pytest.raises(RuntimeError, match="fixture-lost-write"):
        attempts.record_accepted_response(*identity, http_status=201, video=video, settle_in=interrupted)
    bad = [(201, {**video, "snippet": {"channelId": B}}), (200, {**video, "id": "invalid"}), (308, video),
           (201, {**video, "status": {"uploadStatus": "failed"}})]
    for status, body in bad:
        with pytest.raises(ReviewError) as exc:
            attempts.record_accepted_response(*identity, http_status=status, video=body, settle_in=settle)
        assert exc.value.code == "UNCONFIRMED_UPLOAD"
    for account, ticket in (("foreign", claim.quota_id), (s2.account, new_ulid())):
        with pytest.raises(ReviewError) as exc:
            attempts.record_accepted_response(s2.engine, account, receipt["id"], ticket, http_status=201, video=video, settle_in=settle)
        assert exc.value.code == "ATTEMPT_NOT_FOUND"
    with s2.engine.connect() as conn:
        assert conn.execute(select(PublicationAttempt.state, PublicationAttempt.video_id)).one() == ("PUBLISH_STATUS_UNKNOWN", None)
        assert conn.scalar(select(QuotaLedgerEntry.outcome).where(QuotaLedgerEntry.id == claim.quota_id)) == "RESERVED"
    for _ in range(2):
        assert attempts.record_accepted_response(*identity, http_status=201, video=video, settle_in=settle) == video["id"]
    assert attempts.mark_response_unknown(*identity) == "UPLOAD_ACCEPTED"
    assert attempts.recover_interrupted(*identity[:3]) == "UPLOAD_ACCEPTED"
    assert queue.get(lease.job_id)["state"] == "COMPLETED"
    assert queue.get(lease.job_id)["result"] == {"publication_id": receipt["id"], "video_id": video["id"], "state": "UPLOAD_ACCEPTED"}
    with pytest.raises(ReviewError) as exc:
        attempts.record_accepted_response(*identity, http_status=201, video={**video, "id": "12345678901"}, settle_in=settle)
    assert exc.value.code == "REMOTE_ID_CONFLICT"
    with s2.engine.connect() as conn:
        assert conn.execute(select(PublicationAttempt.state, PublicationAttempt.video_id)).one() == ("UPLOAD_ACCEPTED", video["id"])


@pytest.mark.parametrize(("change", "code"), [
    ("readonly", "UPLOAD_AUTHORIZATION_REQUIRED"), ("channel", "CHANNEL_SELECTION_CHANGED"),
    ("rights", "RIGHTS_UNKNOWN"), ("bytes", "RENDER_UNAVAILABLE"), ("generation", "PREPARATION_CHANGED"),
    ("stop", "SUBMISSION_STOPPED"), ("schedule", "PRIVATE_PACKAGE_REQUIRED"),
])
def test_current_authority_rights_bytes_and_destination_required_before_booking(s2, approved, prepared, change, code):
    receipt, grant = prepared
    changes = {}
    if change == "schedule":
        changes["video"] = {**VIDEO, "status": {"privacyStatus": "private", "publishAt": "2040-01-01"}}
    if change == "generation":
        changes["generation"] = 2
    lease = leased(JobQueue(s2.engine), receipt, grant, **changes)
    if change == "readonly":
        grant = replace(grant, scopes=frozenset({"https://www.googleapis.com/auth/youtube.readonly"}))
    elif change == "channel":
        other = youtube_channels.save_channel(s2.engine, "gaming", B)
        youtube_channels.select_channel(s2.engine, "gaming", other["id"])
    elif change == "rights":
        set_rights(s2, "UNKNOWN", None, None)
    elif change == "bytes":
        flip(file_of(s2, approved[2]))
    elif change == "stop":
        set_kill_switch(s2.engine, True, actor="fixture")
    before = counts(s2.engine)
    with pytest.raises(ReviewError) as result:
        attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    assert result.value.code == code
    assert counts(s2.engine) == before


@pytest.mark.parametrize("acknowledged", [False, True])
def test_supervisor_reclaims_upload_according_to_durable_outcome(s2, prepared, acknowledged):
    receipt, grant = prepared
    queue = JobQueue(s2.engine, lease_ttl_s=-1)
    lease = leased(queue, receipt, grant)
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    if acknowledged:
        video = {"kind": "youtube#video", "id": "12345678901", "snippet": {"channelId": A},
                 "status": {"uploadStatus": "processed"}}

        def settle(conn, ticket):
            conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id)
                         .values(outcome=ticket.outcome, http_status=ticket.http_status))

        attempts.record_accepted_response(s2.engine, s2.account, receipt["id"], claim.quota_id,
                                          http_status=200, video=video, settle_in=settle)
    before = counts(s2.engine)
    assert recover(s2.settings, s2.engine, remove_tmp=False).reclaimed_jobs == [lease.job_id]
    assert not recover(s2.settings, s2.engine, remove_tmp=False).reclaimed_jobs
    with s2.engine.connect() as conn:
        state = conn.scalar(select(PublicationAttempt.state))
    job = queue.get(lease.job_id)
    assert (state, job["state"]) == (("UPLOAD_ACCEPTED", "COMPLETED") if acknowledged else
                                    ("PUBLISH_STATUS_UNKNOWN", "PUBLISH_STATUS_UNKNOWN"))
    assert job["lease_token"] is None and job["attempts"] == 1
    if acknowledged:
        assert job["result"]["video_id"] == "12345678901"
    assert queue.lease("replacement", ResourceClass.PUB, now=utcnow() + timedelta(days=1)) is None
    assert counts(s2.engine) == before
