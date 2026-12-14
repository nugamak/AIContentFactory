"""Operator path on a seeded SQLite DB and a rendered/approved FFmpeg master. Google is entirely mocked."""
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import delete, func, select

from factory import cli
from factory.backend.database.base import make_engine
from factory.backend.database.models import Job, PublicationAttempt, QuotaLedgerEntry, YouTubeTransfer
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue, JobSpec, YOUTUBE_UPLOAD_STAGE
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services.publication_attempts import claim_submission
from factory.backend.services.youtube_google import CHANNELS, TOKEN
from factory.backend.services.youtube_private_session import private_session
from factory.backend.workers.runner import Worker
from master_helpers import UI, file_of
from test_s3_bound_upload_sessions import TestVault, URI
from test_s3_confirmed_marker import confirm, draft
from test_s3_local_publications import A
from test_s3_publication_attempts import approved, book_fixture, leased, media, prepare_env, prepared, s2, scenario
from test_s3_youtube_transfer_worker import Channel, config
from test_s3_youtube_upload_credential import Exchange


@pytest.fixture
def operator(s2, scenario, prepared):
    receipt, _ = prepared
    result = confirm(scenario, draft(scenario, receipt).json())
    assert result.status_code == 200, result.text
    confirmed = result.json()
    assert confirmed["confirmed"] is True and confirmed["receipt"] == receipt
    settings = s2.settings.model_copy(update={"youtube_oauth_client_id": "fixture-desktop"})
    return settings, {"account": "gaming", "confirmation": confirmed,
                      "master_sha256": receipt["sha256"], "quota_config": config(settings)}


def no_transport(*args, **kwargs):
    pytest.fail("Offline check or replay reached authorization or transport")


def test_cli_default_checks_only_original_confirmation_without_net_or_mutations(s2, operator, scenario, tmp_path, monkeypatch,
                                                                                 capsys):
    settings, opts = operator
    confirmation = tmp_path / "confirmed.json"
    api, path, _ = scenario
    saved = opts["confirmation"]
    exported = api.post(path + "/youtube-confirmation-export", headers=UI, json={
        **saved["video"]["snippet"], "expected_generation": saved["receipt"]["generation"],
        "marker": saved["marker"], "made_for_kids": False})
    assert exported.status_code == 200 and exported.json() == saved
    confirmation.write_bytes(exported.content)
    argv = ["youtube", "private-session", "--account", "gaming", "--confirmation", str(confirmation),
            "--master-sha256", opts["master_sha256"]]
    parser = cli.build_parser()
    args = parser.parse_args(argv)
    assert args.action is None and args.confirmation == confirmation
    assert parser.parse_args(argv + ["--send-one-private"]).action == "send"
    assert parser.parse_args(argv + ["--resume-original"]).action == "resume"
    with pytest.raises(SystemExit):
        parser.parse_args(argv + ["--send-one-private", "--resume-original"])
    capsys.readouterr()

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr("factory.backend.discovery.config.youtube_config", lambda _: opts["quota_config"])
    monkeypatch.setattr(httpx, "HTTPTransport", no_transport)
    monkeypatch.setattr("webbrowser.open", no_transport)
    monkeypatch.setattr("factory.backend.services.youtube_private_session.WindowsVault", no_transport)
    with s2.engine.connect() as conn:
        jobs = conn.scalar(select(func.count()).select_from(Job))
    assert args.func(args) == 0
    report = json.loads(capsys.readouterr().out)
    receipt = opts["confirmation"]["receipt"]
    assert report == {"checked": True, "existing_state": None, "generation": receipt["generation"],
                      "channel_id": A, "master_sha256": opts["master_sha256"],
                      "publication_id": receipt["id"]}
    with s2.engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job)) == jobs
        assert not conn.scalar(select(func.count()).select_from(QuotaLedgerEntry))
        assert not conn.scalar(select(func.count()).select_from(PublicationAttempt))


def test_sends_one_confirmed_job_and_no_other_pub_job_or_repeated_consent(s2, operator, approved):
    settings, opts = operator
    queue = JobQueue(s2.engine)
    distractor = queue.enqueue(JobSpec(stage="diag.publishing", account_id=s2.account,
                                       resource_class=ResourceClass.PUB, priority=1000, payload={"unrelated": True}))
    receipt = opts["confirmation"]["receipt"]
    provider = Channel(file_of(s2, approved[2]).read_bytes(), A)
    exchange = Exchange(page={"items": [{"kind": "youtube#channel", "id": A}]})
    vault = TestVault()
    vault.write("AIContentFactory/YouTube/fixture-desktop", "desktop-client", "operator-test-secret")
    calls = []

    def route(req):
        url = str(req.url.copy_with(query=None))
        if url == TOKEN:
            assert b"client_secret=operator-test-secret" in req.content
            with ThreadPoolExecutor(max_workers=1) as pool:
                peer = pool.submit(private_session, settings, s2.engine, **opts, action="send",
                                   consent=no_transport, transport=httpx.MockTransport(no_transport), vault=vault)
                with pytest.raises(ReviewError) as busy:
                    peer.result(timeout=15)
                assert busy.value.code == "TRANSFER_BUSY"
        if url in (TOKEN, CHANNELS):
            calls.append("token" if url == TOKEN else "identity")
            return exchange.handle(req)
        assert req.headers["Authorization"] == "Bearer ephemeral-upload-secret"
        if req.method == "POST":
            assert url == "https://www.googleapis.com/upload/youtube/v3/videos"
            assert json.loads(req.content) == opts["confirmation"]["video"]
            calls.append("init")
        else:
            calls.append("chunk")
        return provider(req)

    done = private_session(settings, s2.engine, **opts, action="send", consent=exchange.consent,
                           transport=httpx.MockTransport(route), vault=vault)
    assert (done["state"], done["result"]["video_id"]) == ("COMPLETED", "video123456")
    assert done["result"]["publication_id"] == receipt["id"] and done["job_id"] != distractor.job_id
    assert calls == ["token", "identity", "init", "chunk"] and provider.received == provider.master
    assert queue.get(distractor.job_id)["state"] == "QUEUED" and queue.get(distractor.job_id)["attempts"] == 0
    assert URI in vault.secrets.values()
    assert exchange.exchange["access_token"] not in vault.secrets.values()
    with pytest.raises(ReviewError) as replay:
        private_session(settings, s2.engine, **opts, action="send", consent=no_transport,
                        transport=httpx.MockTransport(no_transport), vault=vault)
    assert replay.value.code == "SUBMISSION_ALREADY_CLAIMED"
    with s2.engine.connect() as conn:
        assert conn.scalars(select(PublicationAttempt.job_id)).all() == [done["job_id"]]
        assert conn.scalars(select(QuotaLedgerEntry.operation)).all().count("videos.insert") == 1


def test_preflight_failures_precede_consent_quota_and_lease(s2, operator):
    settings, opts = operator
    receipt = opts["confirmation"]["receipt"]
    for overrides, expected in [
        ({"master_sha256": "0" * 64}, "READINESS_CHANGED"),
        ({"account": "unknown-fixture-account"}, "ACCOUNT_NOT_FOUND"),
        ({"confirmation": {**opts["confirmation"], "confirmed": False}}, "CONFIRMATION_REQUIRED"),
        ({"confirmation": {**opts["confirmation"], "marker": "unconfirmed"}}, "MARKED_PACKAGE_CHANGED"),
        ({"quota_config": config(settings, status=False)}, "RECOVERY_QUOTA_UNCONFIGURED"),
    ]:
        with pytest.raises(ReviewError) as error:
            private_session(settings, s2.engine, **(opts | overrides), action="send", consent=no_transport,
                            transport=httpx.MockTransport(no_transport))
        assert error.value.code == expected

    set_kill_switch(s2.engine, True, actor="cli")
    with pytest.raises(ReviewError) as stopped:
        private_session(settings, s2.engine, **opts, action="send", consent=no_transport,
                        transport=httpx.MockTransport(no_transport))
    assert stopped.value.code == "SUBMISSION_STOPPED"
    with s2.engine.connect() as conn:
        assert conn.scalar(select(PublicationAttempt.job_id).where(PublicationAttempt.publication_id == receipt["id"])) is None
        assert conn.scalar(select(Job.id).where(Job.stage == YOUTUBE_UPLOAD_STAGE)) is None
        assert conn.scalar(select(func.count()).select_from(QuotaLedgerEntry)) == 0


def test_general_pub_worker_cannot_claim_a_private_upload_without_a_handler(migrated):
    engine = make_engine(migrated.db_url)
    try:
        queue = JobQueue(engine)
        job_id = queue.enqueue(JobSpec(stage=YOUTUBE_UPLOAD_STAGE, resource_class=ResourceClass.PUB,
                                      payload={"candidate": "private-only"})).job_id
        general = Worker(migrated, engine, ResourceClass.PUB, handlers={}, max_jobs=1, idle_exit_s=0)
        assert general.run() == 0
        job = queue.get(job_id)
        assert job["state"] == "QUEUED" and job["attempts"] == 0 and job["lease_token"] is None
    finally:
        engine.dispose()


def test_parked_missing_session_stopped_and_legacy_are_identified_before_oauth(s2, operator, prepared):
    settings, opts = operator
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant, video=opts["confirmation"]["video"])
    claim = claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                             reserve_in=book_fixture(s2.account), require_confirmed_package=True)
    # The worker died after the durable submission claim, before receipt of a session URL.
    assert queue.release_owned_by(lease.worker_uuid, reason="fixture process exit") == [lease.job_id]

    def offline(action):
        return private_session(settings, s2.engine, **opts, action=action, consent=no_transport,
                               transport=httpx.MockTransport(no_transport))

    with pytest.raises(ReviewError) as missing:
        offline("resume")
    assert missing.value.code == "SESSION_UNAVAILABLE"
    assert queue.cancel(lease.job_id) is False
    result = offline("check")
    assert result["existing_state"] == "PUBLISH_STATUS_UNKNOWN"
    assert result["transfer"] == {"acknowledged_bytes": 0, "total_bytes": claim.size_bytes, "stopped": True}
    with pytest.raises(ReviewError) as stopped:
        offline("resume")
    assert stopped.value.code == "TRANSFER_STOPPED"
    # Model a pre-0016 attempt: migration deliberately does not invent a cursor for historical jobs.
    with s2.engine.begin() as conn:
        conn.execute(delete(YouTubeTransfer).where(YouTubeTransfer.job_id == lease.job_id))
    assert "transfer" not in offline("check")
    with pytest.raises(ReviewError) as legacy:
        offline("resume")
    assert legacy.value.code == "TRANSFER_UNTRACKED"
    with s2.engine.connect() as conn:
        assert conn.scalars(select(QuotaLedgerEntry.operation)).all() == ["videos.insert"]
