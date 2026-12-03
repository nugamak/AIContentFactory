"""Use real queue leases and SQLite. Provider responses and credential storage are local fixtures."""
import logging
import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import httpx
import pytest
from alembic import command
from sqlalchemy import select

from factory.backend.core.ids import canonical_json, sha256_hex
from factory.backend.database.base import make_engine
from factory.backend.database.migrate import alembic_config, current_revision, upgrade
from factory.backend.database.models import PublicationAttempt, QuotaLedgerEntry, YouTubeTransfer
from factory.backend.discovery.config import youtube_config
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import publication_attempts as submissions
from factory.backend.services import youtube_channels
from factory.backend.services.youtube_upload_sessions import UploadSessions
from test_s3_publication_attempts import VIDEO, approved, book_fixture, leased, media, prepare_env, prepared, s2, scenario
from test_s3_youtube_recovery_reader import FAKE_BEARER, URI
from test_s3_youtube_verification import TestVault

ALTERNATE = URI + "-other"
REMOTE_VIDEO = "12345678901"


def location(uri=URI):
    return httpx.Response(200, headers={"Location": uri})


def inspect(engine):
    with engine.connect() as conn:
        return conn.execute(select(PublicationAttempt.state, PublicationAttempt.session_uri_sha256,
                                   PublicationAttempt.video_id)).one()


def ledger(engine):
    with engine.connect() as conn:
        return conn.execute(select(QuotaLedgerEntry.operation, QuotaLedgerEntry.outcome, QuotaLedgerEntry.units)
                            .order_by(QuotaLedgerEntry.id)).all()


@pytest.fixture
def worker(s2, prepared):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    vault = TestVault()
    return grant, queue, lease, vault, UploadSessions(s2.engine, vault=vault)


def check(s2, store, grant, claim, handle, *, synthetic_price=True):
    config = youtube_config(s2.settings.configs_dir)
    if synthetic_price:
        config = config.model_copy(update={"operations": {**config.operations, "resumable.status": config.operations["videos.list"]}})
    return store.reconcile(grant, claim.publication_id, claim.quota_id, access_token=FAKE_BEARER,
                           transport=httpx.MockTransport(handle), quota_config=config)


def test_original_initiation_survives_lease_loss_and_only_the_original_session_is_probed(s2, worker, caplog):
    grant, queue, lease, vault, store = worker
    caplog.set_level(logging.INFO, logger="httpx")
    sent, probes = [], []

    def initiate(metadata, size):
        sent.append((metadata, size))
        assert queue.release_owned_by(lease.worker_uuid, reason="fixture restart") == [lease.job_id]
        return location()

    claim = store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account), initiate=initiate)
    assert sent == [(canonical_json(VIDEO).encode(), claim.size_bytes)]
    assert inspect(s2.engine) == ("PUBLISH_STATUS_UNKNOWN", sha256_hex(URI), None)
    assert list(vault.secrets.values()) == [URI]
    assert queue.lease("replacement", ResourceClass.PUB) is None

    def observe(request):
        probes.append(request)
        assert request.method == "PUT" and str(request.url) == URI
        assert request.content == b"" and request.headers["Content-Range"] == f"bytes */{claim.size_bytes}"
        assert request.headers["Authorization"] == "Bearer " + FAKE_BEARER
        return httpx.Response(201, json={"kind": "youtube#video", "id": REMOTE_VIDEO,
                                         "snippet": {"channelId": grant.channel_id}, "status": {"uploadStatus": "processed"}})

    fresh = make_engine(s2.settings.db_url)
    try:
        restarted = UploadSessions(fresh, vault=vault)
        assert check(s2, restarted, grant, claim, observe, synthetic_price=False).reason == "RECOVERY_QUOTA_UNCONFIGURED"
        assert probes == []
        evidence = check(s2, restarted, grant, claim, observe)
        assert (evidence.state, evidence.video_id) == ("REMOTE_VIDEO_FOUND", REMOTE_VIDEO)
        assert len(probes) == 1
        assert inspect(fresh) == ("PUBLISH_STATUS_UNKNOWN", sha256_hex(URI), None)
        assert ledger(fresh) == [("videos.insert", "RESERVED", 1), ("resumable.status", "OK", 1)]
        assert queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
        with pytest.raises(LeaseLost):
            store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account), initiate=initiate)
        assert len(sent) == 1
    finally:
        fresh.dispose()
    assert URI not in caplog.text and FAKE_BEARER not in caplog.text


def test_competing_responses_and_foreign_bindings_cannot_substitute_the_first(s2, worker):
    grant, _, lease, vault, store = worker
    claim = submissions.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    for bad in (replace(grant, account_id="foreign"), replace(grant, channel_id="foreign"), replace(grant, connection_id="foreign"),
                replace(grant, credential="OAUTH"), replace(grant, scopes=frozenset())):
        with pytest.raises(ReviewError):
            store.capture(bad, claim, lease.token, location())
    for bad_claim, token in [(replace(claim, quota_id="other"), lease.token), (claim, "lost"),
                             (replace(claim, metadata=b"changed"), lease.token)]:
        with pytest.raises(ReviewError):
            store.capture(grant, bad_claim, token, location())
    for response in (httpx.Response(201, headers={"Location":URI}), httpx.Response(200),
                     httpx.Response(200, headers=[("Location", URI), ("Location", ALTERNATE)]),
                     location(URI.replace("www.googleapis.com","fixture.invalid")), location(URI+"&upload_id=")):
        with pytest.raises(ReviewError, match="session"):
            store.capture(grant, claim, lease.token, response)
    assert not vault.secrets and inspect(s2.engine) == ("SUBMITTING", None, None)
    barrier = Barrier(2)

    def bind(uri):
        barrier.wait(timeout=10)
        try:
            store.capture(grant, claim, lease.token, location(uri))
            return "stored", uri
        except ReviewError as exc:
            return exc.code, uri

    with ThreadPoolExecutor(2) as pool:
        outcomes = dict(pool.map(bind, (URI, ALTERNATE)))
    assert set(outcomes) == {"stored", "SESSION_CONFLICT"}
    winner = outcomes["stored"]
    store.capture(grant, claim, lease.token, location(winner))
    assert inspect(s2.engine) == ("SUBMITTING", sha256_hex(winner), None)
    assert list(vault.secrets.values()) == [winner]
    assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]


def test_missing_or_changed_vault_record_never_reaches_transport(s2, worker):
    grant, queue, lease, vault, store = worker
    claim = store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account),
                        initiate=lambda metadata, size: location())
    queue.release_owned_by(lease.worker_uuid, reason="fixture restart")
    key, = vault.secrets
    # With no observations yet, a downgrade reaches the original session-binding guard.
    with pytest.raises(RuntimeError, match="session binding"):
        command.downgrade(alembic_config(s2.settings.db_url), "0012")
    assert current_revision(s2.settings.db_url) == "0013" and inspect(s2.engine)[1] == sha256_hex(URI)
    upgrade(s2.settings.db_url)
    vault.fail_read = True
    assert check(s2, store, grant, claim, lambda _: pytest.fail("Unreadable vault reached transport")).reason == "STORE_UNAVAILABLE"
    vault.fail_read = False
    for value in (ALTERNATE, None):
        vault.write(*key, value)
        assert check(s2, store, grant, claim, lambda _: pytest.fail("Unexpected network")).reason == "SESSION_UNAVAILABLE"
        with pytest.raises(ReviewError) as error:
            store.capture(grant, claim, lease.token, location(ALTERNATE))
        assert error.value.code == "SESSION_CONFLICT"
    store.capture(grant, claim, lease.token, location())
    assert vault.read(*key) == URI
    assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
    with pytest.raises(RuntimeError, match="Cannot discard a YouTube upload observation"):
        command.downgrade(alembic_config(s2.settings.db_url), "0012")
    assert current_revision(s2.settings.db_url) == "0015" and inspect(s2.engine)[1] == sha256_hex(URI)


def test_uncertain_response_does_not_book_or_initiate_again(s2, worker):
    grant, _, lease, vault, store = worker
    calls = []
    def timeout(metadata, size):
        calls.append(size)
        raise httpx.ReadTimeout(URI)
    with pytest.raises(ReviewError) as first:
        store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account), initiate=timeout)
    assert first.value.code == "SESSION_OUTCOME_UNKNOWN" and URI not in str(first.value)
    assert inspect(s2.engine) == ("PUBLISH_STATUS_UNKNOWN", None, None) and not vault.secrets
    with pytest.raises(ReviewError) as repeat:
        store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account), initiate=timeout)
    assert repeat.value.code == "SUBMISSION_ALREADY_CLAIMED"
    assert len(calls) == 1 and ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]


class CrashVault:
    """A test file stands in for a second durable store across a real process exit."""
    def __init__(self, path, when):
        self.path, self.when = path, when

    def read(self, locator, user):
        return self.path.read_text(encoding="ascii") if self.path.exists() else None

    def write(self, locator, user, value):
        if self.when == "before":
            os._exit(71)
        self.path.write_text(value, encoding="ascii")
        os._exit(72)


def interrupted_capture(url, grant, claim, token, path, when):
    UploadSessions(make_engine(url), vault=CrashVault(path, when)).capture(grant, claim, token, location())


@pytest.mark.parametrize(("when","exit_code"),[("before",71),("after",72)])
def test_pinned_identity_survives_process_exit_on_either_side_of_vault_write(s2, worker, tmp_path, when, exit_code):
    grant, queue, lease, _, _ = worker
    claim = submissions.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    path = tmp_path / "synthetic-vault"
    process = multiprocessing.get_context("spawn").Process(target=interrupted_capture,
        args=(s2.settings.db_url, grant, claim, lease.token, path, when))
    process.start()
    try:
        process.join(40)
        assert process.exitcode == exit_code
    finally:
        if process.is_alive():
            process.terminate()
            process.join(5)
        process.close()
    queue.release_owned_by(lease.worker_uuid, reason="fixture worker died")
    assert inspect(s2.engine) == ("PUBLISH_STATUS_UNKNOWN", sha256_hex(URI), None)
    assert queue.lease("replacement", ResourceClass.PUB) is None
    restored = UploadSessions(s2.engine, vault=CrashVault(path, when))
    observed = []
    def probe(request):
        observed.append(str(request.url))
        return httpx.Response(308)
    result = check(s2, restored, grant, claim, probe)
    assert result.reason == ("SESSION_UNAVAILABLE" if when == "before" else "SESSION_RANGE")
    assert observed == ([] if when == "before" else [URI])
    with pytest.raises(ReviewError) as different:
        restored.capture(grant, claim, lease.token, location(ALTERNATE))
    assert different.value.code == "SESSION_CONFLICT"


def test_legacy_attempt_upgrades_with_backup_and_cannot_use_an_unpinned_vault_record(s2, worker):
    grant, queue, lease, vault, store = worker
    claim = submissions.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    queue.release_owned_by(lease.worker_uuid, reason="legacy fixture")
    config = alembic_config(s2.settings.db_url)
    command.downgrade(config, "0012")
    assert current_revision(s2.settings.db_url) == "0012"
    before = ledger(s2.engine)
    with s2.engine.connect() as conn:
        old = conn.exec_driver_sql("SELECT * FROM publication_attempts").mappings().one()
        assert "session_uri_sha256" not in old
    saved = upgrade(s2.settings.db_url, s2.settings.db_path, s2.settings.backups_dir)
    assert saved is not None and saved.is_file() and current_revision(s2.settings.db_url) == "0021"
    with s2.engine.connect() as conn:
        current = dict(conn.exec_driver_sql("SELECT * FROM publication_attempts").mappings().one())
        assert current.pop("session_uri_sha256") is None and current == dict(old)
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    vault.fail_read = True  # A legacy attempt must not consult the vault.
    result = check(s2, store, grant, claim, lambda _: pytest.fail("Legacy session probe"))
    assert result.reason == "NO_BOUND_SESSION" and ledger(s2.engine) == before


def test_downgrade_refuses_to_discard_upload_progress(s2, worker):
    grant, _, lease, _, _ = worker
    submissions.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                 reserve_in=book_fixture(s2.account))
    with s2.engine.begin() as conn:
        conn.execute(YouTubeTransfer.__table__.insert().values(
            job_id=lease.job_id, acknowledged=1, dispatched_end=2, stopped=True))
    with pytest.raises(RuntimeError, match="Cannot discard a YouTube transfer journal"):
        command.downgrade(alembic_config(s2.settings.db_url), "0015")
    assert current_revision(s2.settings.db_url) == "0016"
    with s2.engine.connect() as conn:
        assert conn.execute(select(YouTubeTransfer.job_id, YouTubeTransfer.acknowledged,
                                   YouTubeTransfer.dispatched_end, YouTubeTransfer.stopped)).one() == (
            lease.job_id, 1, 2, True)
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_changed_selection_discards_inflight_observation_and_blocks_next_read(s2, worker):
    grant, queue, lease, _, store = worker
    claim = store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account),
                        initiate=lambda metadata, size: location())
    queue.release_owned_by(lease.worker_uuid, reason="fixture restart")
    other = youtube_channels.save_channel(s2.engine, "gaming", "UC" + "b" * 22)
    def switch(request):
        youtube_channels.select_channel(s2.engine, "gaming", other["id"])
        return httpx.Response(308)
    late = check(s2, store, grant, claim, switch)
    assert (late.state, late.reason) == ("UNKNOWN", "CHANNEL_SELECTION_CHANGED")
    following = check(s2, store, grant, claim, lambda _: pytest.fail("Wrong selection reached transport"))
    assert following == late
    assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1), ("resumable.status", "OK", 1)]
