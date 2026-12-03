"""Optional playlist observation uses the original parked attempt and a separate read-only credential."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from factory.backend.database.models import QuotaLedgerEntry, YouTubeUploadObservation
from factory.backend.discovery.config import youtube_config
from factory.backend.jobs.queue import JobQueue, JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import publication_attempts, youtube_channels
from factory.backend.services.youtube_google import CHANNELS, SCOPE, TOKEN, VIDEOS, GoogleReadOnly, VerificationError
from factory.backend.services.youtube_reconciliation import Evidence
from factory.backend.services.youtube_upload_sessions import UploadSessions
from factory.backend.services.youtube_verification import ChannelVerification
from test_s3_bound_upload_sessions import FAKE_BEARER, URI, TestVault, inspect, ledger, location
from test_s3_confirmed_marker import confirm, draft
from test_s3_publication_attempts import approved, book_fixture, leased, media, prepare_env, prepared, s2, scenario
from test_s3_session_resolution import confirmed, events, late_original
from test_s3_youtube_reconciliation import VIDEO, listed


@pytest.fixture
def marked_attempt(s2, prepared, scenario):
    receipt, grant = prepared
    offer = draft(scenario, receipt).json()
    assert confirm(scenario, offer).is_success
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant, video=offer["video"])
    claim = publication_attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                                  reserve_in=book_fixture(s2.account))
    assert queue.release_owned_by(lease.worker_uuid, reason="offline fixture") == [lease.job_id]
    vault = TestVault()
    return SimpleNamespace(grant=grant, claim=claim, queue=queue, lease=lease, vault=vault,
                           sessions=UploadSessions(s2.engine, vault=vault), offer=offer)


def never(*_args, **_kwargs):
    pytest.fail("Unexpected I/O")


class NoLookup:
    observe_marked_upload = staticmethod(never)


def observe(s2, attempt, handle=never, *, verifier=None, pages=1, priced=True):
    config = youtube_config(s2.settings.configs_dir)
    if priced:
        config = config.model_copy(update={"operations": {**config.operations, "resumable.status": config.operations["videos.list"]}})
    return attempt.sessions.reconcile(attempt.grant, attempt.claim.publication_id, attempt.claim.quota_id,
                                      access_token=FAKE_BEARER, transport=httpx.MockTransport(handle), quota_config=config,
                                      playlist_verification=verifier, page_budget=pages)


@pytest.mark.parametrize("captured", [False, True])
def test_explicit_playlist_finds_exact_video_without_settling_original_attempt(s2, marked_attempt, captured, scenario):
    a = marked_attempt
    calls = []
    playlist = "UUtrustedFixtureUploads"
    description = a.offer["video"]["snippet"]["description"]

    def session(request):
        assert captured and request.method == "PUT" and str(request.url) == URI and not request.content
        assert request.headers["Authorization"] == "Bearer " + FAKE_BEARER
        calls.append("session")
        return httpx.Response(404)

    def google_wire(request):
        url = str(request.url).split("?")[0]
        if url == TOKEN:
            assert request.method == "POST" and parse_qs(request.content.decode())["grant_type"] == ["refresh_token"]
            calls.append("refresh")
            return httpx.Response(200, json={"scope": SCOPE, "token_type": "Bearer", "access_token": "fixture-reader"})
        assert request.method == "GET" and request.headers["Authorization"] == "Bearer fixture-reader"
        if url == CHANNELS:
            assert request.url.params["mine"] == "true" and "contentDetails" in request.url.params["part"]
            calls.append("owned channel")
            return httpx.Response(200, json={"items": [{"kind": "youtube#channel", "id": a.grant.channel_id,
                "contentDetails": {"relatedPlaylists": {"uploads": playlist}}}]})
        if url.endswith("/playlistItems"):
            assert request.url.params["playlistId"] == playlist
            calls.append("uploads")
            row = listed(vid=VIDEO, marker=a.offer["marker"], owner=a.grant.channel_id)
            row["snippet"].update(playlistId=playlist, description=description)
            return httpx.Response(200, json={"items": [row]})
        assert url == VIDEOS and request.url.params["id"] == VIDEO
        calls.append("exact video")
        video = confirmed(a.grant, VIDEO)
        video["snippet"]["description"] = description
        return httpx.Response(200, json={"items": [video]})

    @contextmanager
    def provider(client_id, secret):
        wire = httpx.MockTransport(google_wire)
        with httpx.Client(transport=wire, trust_env=False, follow_redirects=False) as http:
            yield GoogleReadOnly(client_id, secret, http, never, video_transport=wire)

    if captured:
        a.sessions.capture(a.grant, a.claim, a.lease.token, location())
    before = inspect(s2.engine)
    settings = s2.settings.model_copy(update={"youtube_oauth_client_id": "fixture-reader-client"})
    vault = TestVault()
    verifier = ChannelVerification(settings, s2.engine, vault=vault, provider=provider)
    vault.write(verifier.locator(a.grant.connection_id), "refresh", "fixture-read-refresh")
    found = observe(s2, a, session, verifier=verifier, priced=captured)
    assert (found.reason, found.video_id) == ("UPLOADS_MARKER", VIDEO)
    queued = queue_row(scenario, a.lease.job_id)
    assert queued["upload_observation"] == {"outcome": "VIDEO_CONFIRMED", "video_id": VIDEO}
    assert queued["state"] == "PUBLISH_STATUS_UNKNOWN" and queued["result"] is None
    assert calls == (["session"] if captured else []) + ["refresh", "owned channel", "uploads", "exact video"]
    assert inspect(s2.engine) == before and before[0] == "PUBLISH_STATUS_UNKNOWN" and before[2] is None
    assert a.queue.get(a.lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN" and not events(s2.engine)
    with s2.engine.connect() as conn:
        rows = conn.execute(select(QuotaLedgerEntry.operation, QuotaLedgerEntry.outcome, QuotaLedgerEntry.credential,
                                   QuotaLedgerEntry.account_id).order_by(QuotaLedgerEntry.id)).all()
    expected = [("videos.insert", "RESERVED", "FIXTURE")]
    if captured:
        expected.append(("resumable.status", "OK", "FIXTURE"))
    expected.extend((name, "OK", "OAUTH") for name in ("channels.list", "playlistItems.list", "videos.list"))
    assert list(rows) == [(*row, s2.account) for row in expected]


def test_playlist_lookup_is_opt_in_and_session_results_have_priority(s2, marked_attempt):
    a = marked_attempt
    for pages in (-1, 21, True, 1.5):
        with pytest.raises(ValueError, match="page budget"):
            observe(s2, a, verifier=NoLookup(), pages=pages)
    assert observe(s2, a, verifier=NoLookup(), pages=0).reason == "NO_BOUND_SESSION"
    assert observe(s2, a, pages=1).reason == "NO_BOUND_SESSION"
    for grant in (replace(a.grant, account_id="other"), replace(a.grant, scopes=frozenset())):
        with pytest.raises(ReviewError):
            observe(s2, SimpleNamespace(**{**vars(a), "grant": grant}), verifier=NoLookup())
    assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
    a.sessions.capture(a.grant, a.claim, a.lease.token, location())
    a.vault.fail_read = True
    assert observe(s2, a, verifier=NoLookup()).reason == "STORE_UNAVAILABLE"
    a.vault.fail_read = False
    key, = a.vault.secrets
    for value in (None, URI + "-replaced"):
        a.vault.write(*key, value)
        assert observe(s2, a, verifier=NoLookup()).reason == "SESSION_UNAVAILABLE"
    a.vault.write(*key, URI)
    assert observe(s2, a, verifier=NoLookup(), priced=False).reason == "RECOVERY_QUOTA_UNCONFIGURED"
    assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1)]
    assert observe(s2, a, lambda req: httpx.Response(308), verifier=NoLookup()).reason == "SESSION_RANGE"
    assert observe(s2, a, lambda req: httpx.Response(201, json=confirmed(a.grant)), verifier=NoLookup()).reason == "SESSION_VIDEO"
    assert observe(s2, a, lambda req: httpx.Response(503), verifier=NoLookup()).reason == "READ_UNAVAILABLE"
    assert inspect(s2.engine)[0] == "PUBLISH_STATUS_UNKNOWN"


def test_selection_or_session_arriving_during_read_invalidates_result(s2, marked_attempt):
    a = marked_attempt
    other = youtube_channels.save_channel(s2.engine, "gaming", "UC" + "b" * 22)

    class DuringLookup:
        def __init__(self, change):
            self.change = change

        def observe_marked_upload(self, attempt, *, page_budget):
            assert page_budget == 1 and attempt.channel_id == a.grant.channel_id
            self.change()
            return Evidence("REMOTE_VIDEO_FOUND", "UPLOADS_MARKER", video_id=VIDEO)

    switch = lambda: youtube_channels.select_channel(s2.engine, "gaming", other["id"])
    assert observe(s2, a, verifier=DuringLookup(switch)).reason == "CHANNEL_SELECTION_CHANGED"
    assert observe(s2, a, verifier=NoLookup()).reason == "CHANNEL_SELECTION_CHANGED"
    youtube_channels.select_channel(s2.engine, "gaming", a.grant.connection_id)
    def capture():
        a.sessions.capture(a.grant, a.claim, a.lease.token, location())
    assert observe(s2, a, verifier=DuringLookup(capture)).reason == "ATTEMPT_CHANGED"

    def switch_during_probe(_request):
        switch()
        return httpx.Response(404)
    assert observe(s2, a, switch_during_probe, verifier=NoLookup()).reason == "CHANNEL_SELECTION_CHANGED"
    assert a.queue.get(a.lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN" and not events(s2.engine)


def test_no_playlist_for_original_attempt_without_confirmed_marker(s2, prepared):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    claim = publication_attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                                 reserve_in=book_fixture(s2.account))
    queue.release_owned_by(lease.worker_uuid, reason="offline fixture")
    a = SimpleNamespace(grant=grant, claim=claim, sessions=UploadSessions(s2.engine, vault=TestVault()))
    assert observe(s2, a, verifier=NoLookup()).reason == "NO_BOUND_SESSION"
    a.sessions.capture(grant, claim, lease.token, location())
    assert observe(s2, a, lambda req: httpx.Response(404), verifier=NoLookup()).reason == "NO_MARKER_BINDING"
    assert queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"


def queue_row(scenario, job_id):
    api, _, _ = scenario
    response = api.get("/api/queue/jobs", params={"account": "gaming"})
    assert response.is_success
    return next(job for job in response.json()["jobs"] if job["id"] == job_id)


def test_queue_no_match_requires_complete_scan_and_is_scoped_to_original_job(s2, marked_attempt, scenario):
    a = marked_attempt
    api, _, _ = scenario
    assert queue_row(scenario, a.lease.job_id)["upload_observation"] is None
    other_job = a.queue.enqueue(JobSpec(stage=publication_attempts.STAGE, resource_class=ResourceClass.PUB,
                                        account_id=a.grant.account_id, payload={"publication_id": a.claim.publication_id}))
    playlist = "UUfixtureQueue"
    more = True
    calls = []

    def google_wire(req):
        calls.append(req.url.path)
        if str(req.url).split("?")[0] == TOKEN:
            return httpx.Response(200, json={"scope": SCOPE, "token_type": "Bearer", "access_token": "fixture"})
        if str(req.url).split("?")[0] == CHANNELS:
            return httpx.Response(200, json={"items": [{"kind": "youtube#channel", "id": a.grant.channel_id,
                                "contentDetails": {"relatedPlaylists": {"uploads": playlist}}}]})
        assert req.url.path.endswith("/playlistItems") and req.url.params["playlistId"] == playlist
        return httpx.Response(200, json={"items": [], **({"nextPageToken": "NEXT"} if more else {})})

    @contextmanager
    def provider(client_id, secret):
        wire = httpx.MockTransport(google_wire)
        with httpx.Client(transport=wire, trust_env=False) as http:
            yield GoogleReadOnly(client_id, secret, http, never, video_transport=wire)

    settings = s2.settings.model_copy(update={"youtube_oauth_client_id": "fixture-queue"})
    vault = TestVault()
    verifier = ChannelVerification(settings, s2.engine, vault=vault, provider=provider)
    vault.write(verifier.locator(a.grant.connection_id), "refresh", "fixture")
    assert observe(s2, a, verifier=verifier).reason == "PAGE_BUDGET"
    assert queue_row(scenario, a.lease.job_id)["upload_observation"] == {"outcome": "INDETERMINATE"}
    more = False
    assert observe(s2, a, verifier=verifier).reason == "MARKER_NOT_FOUND"
    count = len(calls)
    for _ in range(2):
        job = queue_row(scenario, a.lease.job_id)
        assert job["upload_observation"] == {"outcome": "NO_EVIDENCE"}
        assert job["state"] == "PUBLISH_STATUS_UNKNOWN" and job["result"] is None
    assert len(calls) == count
    own = api.get("/api/queue/jobs").json()["jobs"]
    assert any(other["id"] == other_job.job_id for other in own)
    assert all(other["upload_observation"] is None for other in own if other["id"] != a.lease.job_id)
    assert a.lease.job_id not in {job["id"] for job in api.get("/api/queue/jobs?account=food").json()["jobs"]}
    with pytest.raises(ReviewError, match="Unknown submission"):
        observe(s2, SimpleNamespace(**{**vars(a), "grant": replace(a.grant, account_id="wrong")}), verifier=verifier)
    assert len(calls) == count


def test_queue_overlapping_and_interrupted_reads_preserve_order_and_original_receipt(s2, marked_attempt, scenario):
    a = marked_attempt
    entered, release = Event(), Event()

    class HeldReader:
        def observe_marked_upload(self, attempt, *, page_budget):
            entered.set()
            assert release.wait(10)
            return Evidence("UNKNOWN", "MARKER_NOT_FOUND")

    a.sessions.capture(a.grant, a.claim, a.lease.token, location())
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(observe, s2, a, lambda _: httpx.Response(404), verifier=HeldReader())
        try:
            assert entered.wait(10)
            assert queue_row(scenario, a.lease.job_id)["upload_observation"] is None
            assert observe(s2, a, lambda _: httpx.Response(201, json=confirmed(a.grant, VIDEO))).reason == "SESSION_VIDEO"
        finally:
            release.set()
        assert old.result(timeout=10).reason == "MARKER_NOT_FOUND"
    seen = queue_row(scenario, a.lease.job_id)
    assert seen["upload_observation"] == {"outcome": "VIDEO_CONFIRMED", "video_id": VIDEO}
    assert seen["result"] is None and seen["state"] == "PUBLISH_STATUS_UNKNOWN"
    assert observe(s2, a, lambda _: httpx.Response(308)).reason == "SESSION_RANGE"
    assert queue_row(scenario, a.lease.job_id)["upload_observation"] == {"outcome": "INDETERMINATE"}
    with s2.engine.connect() as conn:
        journal = conn.execute(select(YouTubeUploadObservation.outcome, YouTubeUploadObservation.video_id)
                               .where(YouTubeUploadObservation.job_id == a.lease.job_id)
                               .order_by(YouTubeUploadObservation.id)).all()
    assert journal == [("NO_EVIDENCE", None), ("VIDEO_CONFIRMED", VIDEO), ("INDETERMINATE", None)]
    assert inspect(s2.engine)[0] == "PUBLISH_STATUS_UNKNOWN" and not events(s2.engine)
    parked = (a.grant, a.queue, a.lease, a.sessions, a.claim)
    assert late_original(s2, parked, VIDEO) == VIDEO
    final = queue_row(scenario, a.lease.job_id)
    assert final["state"] == "COMPLETED" and final["upload_observation"] is None
    assert final["result"] == {"state": "UPLOAD_ACCEPTED", "publication_id": a.claim.publication_id, "video_id": VIDEO}
    with s2.engine.connect() as conn:
        assert conn.execute(select(YouTubeUploadObservation.outcome, YouTubeUploadObservation.video_id)
                            .where(YouTubeUploadObservation.job_id == a.lease.job_id)
                            .order_by(YouTubeUploadObservation.id)).all() == journal


def test_observation_database_rejects_unsafe_shapes_and_preserves_unfinished_and_confirmed(s2, marked_attempt, scenario):
    a = marked_attempt
    for outcome, video_id in [(None, VIDEO), ("INDETERMINATE", VIDEO), ("NO_EVIDENCE", VIDEO),
                              ("VIDEO_CONFIRMED", None), ("VIDEO_CONFIRMED", "short"),
                              ("VIDEO_CONFIRMED", "0123456789!"), ("VIDEO_CONFIRMED", VIDEO + "\0extra"),
                              ("VIDEO_CONFIRMED", b"12345\x00\xff6789"), ("OTHER", None)]:
        with pytest.raises(IntegrityError), s2.engine.begin() as conn:
            conn.execute(YouTubeUploadObservation.__table__.insert().values(
                job_id=a.lease.job_id, outcome=outcome, video_id=video_id))
    a.sessions.capture(a.grant, a.claim, a.lease.token, location())
    observe(s2, a, lambda _: httpx.Response(201, json=confirmed(a.grant, VIDEO)))
    # Simulate shutdown after the second check was allocated but before it returned.
    with s2.engine.begin() as conn:
        conn.execute(YouTubeUploadObservation.__table__.insert().values(job_id=a.lease.job_id))
    s2.engine.dispose()
    assert queue_row(scenario, a.lease.job_id)["upload_observation"] == {"outcome": "VIDEO_CONFIRMED", "video_id": VIDEO}
