"""Private initiation against an in-memory Google transport, with the real local claim and quota gates."""
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import canonical_json, sha256_hex
from factory.backend.database.models import Job, PublicationAttempt, QuotaLedgerEntry
from factory.backend.discovery.config import youtube_config
from factory.backend.discovery.quota import QuotaGuard, QuotaRefused, Ticket, bucket_status
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.review.service import ReviewError
from factory.backend.services.youtube_upload_initiation import initiate_private_upload
from factory.backend.services.youtube_upload_sessions import UploadSessions
from test_s3_bound_upload_sessions import FAKE_BEARER, URI, TestVault, inspect, ledger
from test_s3_confirmed_marker import confirm, draft
from test_s3_publication_attempts import approved, leased, media, prepare_env, prepared, s2, scenario


@pytest.fixture
def private_job(s2, prepared, scenario):
    receipt, grant = prepared
    grant = replace(grant, credential="OAUTH")
    offer = draft(scenario, receipt).json()
    assert confirm(scenario, offer).is_success
    lease = leased(JobQueue(s2.engine), receipt, grant, video=offer["video"])
    vault = TestVault()
    return grant, lease, offer, vault, UploadSessions(s2.engine, vault=vault)


def call(s2, job, wire, *, grant=None, bearer=FAKE_BEARER, reserve=None):
    original, lease, _, _, sessions = job
    quota = QuotaGuard(s2.engine, youtube_config(s2.settings.configs_dir), "OAUTH", account_id=s2.account)
    return initiate_private_upload(sessions, s2.paths, lease.job_id, lease.token, grant or original,
                                   access_token=bearer, transport=httpx.MockTransport(wire),
                                   reserve_in=reserve or quota.reserve_in)


def test_single_booked_post_uses_exact_private_utf8_package_and_approved_size(s2, private_job, caplog, capsys):
    grant, lease, offer, vault, _ = private_job
    caplog.set_level(logging.INFO)
    requests = []
    exact = canonical_json(offer["video"]).encode("utf-8")
    assert offer["video"]["status"]["privacyStatus"] == "private" and offer["marker"].encode() in exact
    assert len(exact) > len(exact.decode("utf-8"))

    def wire(request):
        requests.append(request)
        assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
        with s2.engine.connect() as conn:
            attempt = conn.execute(select(PublicationAttempt.size_bytes, PublicationAttempt.package_sha256,
                                          PublicationAttempt.job_id, PublicationAttempt.channel_id)).one()
            assert conn.execute(select(QuotaLedgerEntry.credential, QuotaLedgerEntry.account_id,
                                       QuotaLedgerEntry.bucket)).one() == ("OAUTH", grant.account_id, "VIDEO_UPLOADS")
        assert attempt[1:] == (sha256_hex(exact), lease.job_id, grant.channel_id)
        assert request.method == "POST" and str(request.url.copy_with(query=None)) == "https://www.googleapis.com/upload/youtube/v3/videos"
        assert list(request.url.params.multi_items()) == [("uploadType", "resumable"), ("part", "snippet,status")]
        assert request.headers["Authorization"] == "Bearer " + FAKE_BEARER
        assert request.headers["Content-Type"] == "application/json; charset=UTF-8"
        assert request.headers["Content-Length"] == str(len(exact)) and request.content == exact
        assert request.headers["X-Upload-Content-Type"] == "video/mp4"
        assert request.headers["X-Upload-Content-Length"] == str(attempt.size_bytes)
        assert FAKE_BEARER not in str(request.url) and FAKE_BEARER.encode() not in request.content
        return httpx.Response(200, headers={"Location": URI})

    claim = call(s2, private_job, wire)
    assert claim.metadata == exact and inspect(s2.engine) == ("SUBMITTING", sha256_hex(URI), None)
    assert list(vault.secrets.values()) == [URI]
    with pytest.raises(ReviewError, match="original attempt"):
        call(s2, private_job, wire)
    assert len(requests) == 1 and ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
    logged = caplog.text + capsys.readouterr().err
    assert all(secret not in logged for secret in (FAKE_BEARER, URI))


@pytest.mark.parametrize("response", ["lost", "redirect", "missing-location", "wrong-origin"])
def test_uncertain_initiation_does_not_follow_redirect_or_replay(s2, private_job, response, caplog, capsys):
    caplog.set_level(logging.INFO)
    calls = []

    def wire(request):
        calls.append(request.method)
        if response == "lost":
            raise httpx.ReadTimeout(FAKE_BEARER + URI, request=request)
        if response == "redirect":
            return httpx.Response(307, headers={"Location": "https://other.invalid/never"})
        if response == "wrong-origin":
            return httpx.Response(200, headers={"Location": "https://other.invalid/never"})
        return httpx.Response(200)

    with pytest.raises(ReviewError) as error:
        call(s2, private_job, wire)
    assert error.value.code == "SESSION_OUTCOME_UNKNOWN"
    assert inspect(s2.engine) == ("PUBLISH_STATUS_UNKNOWN", None, None) and not private_job[3].secrets
    with pytest.raises(ReviewError, match="original attempt"):
        call(s2, private_job, wire)
    assert calls == ["POST"] and ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
    messages = str(error.value) + caplog.text + capsys.readouterr().err
    assert all(value not in messages for value in (FAKE_BEARER, URI, "other.invalid"))


@pytest.mark.parametrize(("reason", "exhausted"), [
    ("quotaExceeded", True), ("dailyLimitExceeded", True), ("rateLimitExceeded", False),
    ("uploadLimitExceeded", False), (None, False),
])
def test_init_403_stops_only_a_proven_exhausted_bucket_without_replaying(s2, private_job, reason, exhausted):
    calls = []
    def wire(request):
        calls.append(request.method)
        if reason is None:
            return httpx.Response(403, content=b"unreadable")
        return httpx.Response(403, json={"error": {"errors": [{"reason": reason}]}})

    with pytest.raises(ReviewError) as first:
        call(s2, private_job, wire)
    assert first.value.code == "SESSION_OUTCOME_UNKNOWN"
    assert inspect(s2.engine) == ("PUBLISH_STATUS_UNKNOWN", None, None)
    assert not private_job[3].secrets
    with pytest.raises(ReviewError) as replay:
        call(s2, private_job, wire)
    assert replay.value.code == "SUBMISSION_ALREADY_CLAIMED" and calls == ["POST"]
    assert ledger(s2.engine) == [("videos.insert", "QUOTA_EXCEEDED" if exhausted else "RESERVED", 1)]
    guard = QuotaGuard(s2.engine, youtube_config(s2.settings.configs_dir), "OAUTH", account_id=s2.account)
    with s2.engine.connect() as conn:
        buckets = bucket_status(conn, guard.cfg, guard.clock())["buckets"]
        assert buckets["VIDEO_UPLOADS"]["provider_exhausted"] is exhausted
        assert not buckets["DEFAULT"]["provider_exhausted"]
    if exhausted:
        with pytest.raises(QuotaRefused) as refused, guard.request("videos.insert"):
            pytest.fail("A second upload reservation was allowed")
        assert refused.value.code == "PROVIDER_QUOTA_EXHAUSTED"
        with s2.engine.connect() as conn:
            assert conn.scalar(select(QuotaLedgerEntry.http_status)) == 403


def test_invalid_bearer_wrong_scope_binding_and_unbooked_operation_cannot_send(s2, private_job):
    grant = private_job[0]
    def never(_):
        pytest.fail("Unauthorized initiation reached the transport")
    for token in ("", "fixture\r\nInjected: x", "fixture\""):
        with pytest.raises(ValueError, match="Invalid upload authorization"):
            call(s2, private_job, never, bearer=token)
    with pytest.raises(ReviewError) as denied:
        call(s2, private_job, never, grant=replace(grant, credential="FIXTURE"), reserve=never)
    assert denied.value.code == "UPLOAD_AUTHORIZATION_REQUIRED" and denied.value.status == 403
    for wrong in (replace(grant, scopes=frozenset({"https://www.googleapis.com/auth/youtube.readonly"})),
                  replace(grant, credential="OTHER"), replace(grant, connection_id="wrong"),
                  replace(grant, account_id="wrong")):
        with pytest.raises((ReviewError, LeaseLost)):
            call(s2, private_job, never, grant=wrong)
    with pytest.raises(ValueError, match="account-bound reservation"):
        call(s2, private_job, never, reserve=lambda conn, operation: Ticket("unbooked", operation))
    with s2.engine.connect() as conn:
        assert conn.scalar(select(PublicationAttempt.job_id)) is None
    assert not ledger(s2.engine)


def test_unconfirmed_legacy_package_does_not_book_or_send(s2, prepared):
    receipt, grant = prepared
    grant = replace(grant, credential="OAUTH")
    lease = leased(JobQueue(s2.engine), receipt, grant)
    job = (grant, lease, None, None, UploadSessions(s2.engine, vault=TestVault()))
    def never(*_):
        pytest.fail("An unconfirmed package reached the reservation or transport")
    with pytest.raises(ReviewError) as error:
        call(s2, job, never, reserve=never)
    assert error.value.code == "MARKED_PACKAGE_CONFIRMATION_REQUIRED" and not ledger(s2.engine)
    with s2.engine.connect() as conn:
        assert conn.scalar(select(PublicationAttempt.job_id)) is None


def test_concurrent_private_initiations_send_one_booked_post(s2, private_job):
    entered, release = Event(), Event()
    requests = []

    def wire(request):
        requests.append(request.method)
        assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
        entered.set()
        assert release.wait(30)
        return httpx.Response(200, headers={"Location": URI})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(call, s2, private_job, wire)
        try:
            assert entered.wait(30)
            second = pool.submit(call, s2, private_job, wire)
            with pytest.raises(ReviewError) as error:
                second.result(timeout=30)
            assert error.value.code == "SUBMISSION_ALREADY_CLAIMED"
        finally:
            release.set()
        claim = first.result(timeout=30)
    with s2.engine.connect() as conn:
        assert conn.scalars(select(PublicationAttempt.quota_id)).all() == [claim.quota_id]
    assert requests == ["POST"] and ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
    assert list(private_job[3].secrets.values()) == [URI]


def test_edit_after_operator_confirmation_cannot_book_or_send(s2, private_job):
    lease, offer = private_job[1:3]
    with s2.engine.begin() as conn:
        payload = conn.scalar(select(Job.payload).where(Job.id == lease.job_id))
        snippet = offer["video"]["snippet"]
        changed = {**snippet, "description": "Unconfirmed extra text\n" + snippet["description"]}
        video = {**offer["video"], "snippet": changed}
        assert offer["marker"] in video["snippet"]["description"].splitlines()
        conn.execute(update(Job).where(Job.id == lease.job_id).values(payload={**payload, "video": video}))

    def never(*_):
        pytest.fail("Changed metadata reached quota reservation or transport")
    with pytest.raises(ReviewError) as error:
        call(s2, private_job, never, reserve=never)
    assert error.value.code == "MARKED_PACKAGE_CONFIRMATION_REQUIRED" and not ledger(s2.engine)
    with s2.engine.connect() as conn:
        assert conn.scalar(select(PublicationAttempt.job_id)) is None
