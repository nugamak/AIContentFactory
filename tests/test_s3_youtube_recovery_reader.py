import gzip
import logging
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select

from factory.backend.core.ids import sha256_hex
from factory.backend.database.models import QuotaLedgerEntry
from factory.backend.discovery.quota import QuotaGuard
from factory.backend.services.youtube_reconciliation import reconcile_unknown
from factory.backend.services.youtube_recovery_reader import YouTubeRecoveryReader
from test_discovery import cfg, disc
from test_s3_youtube_reconciliation import ATTEMPT, VIDEO, listed, video


FAKE_SESSION_ID = "fixture-only-session-handle"
URI = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=" + FAKE_SESSION_ID
FAKE_BEARER = "fixture-only-access"


def ledger(engine):
    t = QuotaLedgerEntry.__table__
    with engine.connect() as conn:
        return conn.execute(select(t.c.operation, t.c.outcome, t.c.account_id).order_by(t.c.created_at, t.c.id)).all()


def build(disc, handle, uri=URI, fixture_status_cost=True):
    settings, engine, gaming, _ = disc
    attempt = replace(ATTEMPT, account_id=gaming.id)
    config = cfg(settings)
    if fixture_status_cost:
        # Synthetic cost for testing the reservation protocol, independent of Google's actual billing.
        config = config.model_copy(update={"operations": {**config.operations, "resumable.status": config.operations["videos.list"]}})
    guard = QuotaGuard(engine, config, "FIXTURE", account_id=gaming.id)
    reader = YouTubeRecoveryReader(attempt, session_uri=uri, access_token=FAKE_BEARER,
                                  transport=httpx.MockTransport(handle), quota=guard)
    return attempt, reader


def test_status_uses_empty_put_with_exact_total_and_no_media_or_url_in_logs(disc, caplog):
    calls = []
    def handle(request):
        calls.append(request)
        assert request.method == "PUT" and str(request.url) == URI
        assert request.headers["Content-Range"] == "bytes */512" and request.headers["Content-Length"] == "0"
        assert request.content == b"" and request.headers["Authorization"] == "Bearer " + FAKE_BEARER
        return httpx.Response(201, json=video())
    attempt, reader = build(disc, handle)
    with caplog.at_level(logging.INFO):
        assert reconcile_unknown(attempt, reader, page_budget=1).video_id == VIDEO
    assert len(calls) == 1 and ledger(disc[1]) == [("resumable.status", "OK", attempt.account_id)]
    assert FAKE_SESSION_ID not in caplog.text and FAKE_BEARER not in caplog.text


def test_expired_session_scans_bound_playlist_and_books_every_page(disc):
    paths = []
    def handle(request):
        paths.append(request.url.path)
        assert request.content == b""
        if request.method == "PUT":
            return httpx.Response(404)
        assert request.method == "GET" and request.url.params["playlistId"] == ATTEMPT.uploads_playlist
        assert request.headers["Authorization"] == "Bearer " + FAKE_BEARER
        if "pageToken" not in request.url.params:
            return httpx.Response(200, json={"items": [], "nextPageToken": "second"})
        assert request.url.params["pageToken"] == "second"
        return httpx.Response(200, json={"items": [listed()]})
    attempt, reader = build(disc, handle)
    result = reconcile_unknown(attempt, reader, page_budget=2)
    assert (result.state, result.video_id) == ("REMOTE_VIDEO_FOUND", VIDEO)
    assert paths == ["/upload/youtube/v3/videos", "/youtube/v3/playlistItems", "/youtube/v3/playlistItems"]
    assert ledger(disc[1]) == [("resumable.status", "OK", attempt.account_id)] + [("playlistItems.list", "OK", attempt.account_id)] * 2


@pytest.mark.parametrize("error,outcome", [(httpx.ConnectError,"NOT_SENT"),(httpx.ReadTimeout,"ERROR")])
def test_uncertain_network_accounting_and_no_transport_retry(disc, error, outcome, caplog):
    calls = []
    def handle(request):
        calls.append(request.method)
        raise error("private fixture detail " + FAKE_BEARER)
    attempt, reader = build(disc, handle, uri=None)
    with caplog.at_level(logging.INFO):
        assert reconcile_unknown(attempt, reader, page_budget=3).state == "UNKNOWN"
    assert calls == ["GET"] and ledger(disc[1]) == [("playlistItems.list", outcome, attempt.account_id)]
    assert FAKE_BEARER not in caplog.text


def test_quota_failure_blocks_later_lookups_before_transport(disc):
    calls = []
    def handle(request):
        calls.append(request.method)
        return httpx.Response(403, json={"error":{"errors":[{"reason":"quotaExceeded"}]}})
    attempt, reader = build(disc, handle, uri=None)
    assert reconcile_unknown(attempt, reader, page_budget=1).state == "UNKNOWN"
    assert reconcile_unknown(attempt, reader, page_budget=1).reason == "PROVIDER_QUOTA_EXHAUSTED"
    assert calls == ["GET"] and ledger(disc[1]) == [("playlistItems.list","QUOTA_EXCEEDED",attempt.account_id)]


def test_wrong_attempt_redirect_and_unknown_provider_body_never_transfer(disc):
    calls = []
    def handle(request):
        calls.append(request.method)
        return httpx.Response(307, headers={"Location": "https://example.invalid/fixture"})
    attempt, reader = build(disc, handle)
    assert reconcile_unknown(replace(attempt, generation=3), reader, page_budget=1).state == "UNKNOWN"
    assert calls == []
    assert reconcile_unknown(attempt, reader, page_budget=1).state == "UNKNOWN"
    assert calls == ["PUT"] and ledger(disc[1]) == [("resumable.status", "ERROR", attempt.account_id)]


@pytest.mark.parametrize("bad", [
    URI.replace("https:", "http:"), URI.replace("www.googleapis.com", "elsewhere.invalid"),
    URI.replace("www.googleapis.com", "user@www.googleapis.com"), URI + "#extra",
    URI.replace("/upload/", "/other/"), URI + "&upload_id=a", URI.replace("upload_id=", "other=")
])
def test_unrecognized_session_uris_never_reach_transport(disc, bad):
    with pytest.raises(ValueError, match="Unrecognized"):
        build(disc, lambda request: pytest.fail("unexpected transport"), uri=bad)


def test_cross_account_quota_rejected_before_read(disc):
    settings, engine, _, food = disc
    with pytest.raises(ValueError, match="different account"):
        YouTubeRecoveryReader(ATTEMPT, session_uri=URI, access_token=FAKE_BEARER,
                             transport=httpx.MockTransport(lambda r: pytest.fail("unexpected transport")),
                             quota=QuotaGuard(engine,cfg(settings),"FIXTURE",account_id=food.id))


def test_session_status_without_configured_quota_rule_is_blocked_before_wire(disc):
    attempt, reader = build(disc, lambda request: pytest.fail("Unbudgeted request"), fixture_status_cost=False)
    assert reconcile_unknown(attempt, reader, page_budget=1).reason == "RECOVERY_QUOTA_UNCONFIGURED"
    assert ledger(disc[1]) == []


@pytest.mark.parametrize("response,state,reason,prefix,outcome", [
    (httpx.Response(308), "SESSION_INCOMPLETE", "SESSION_RANGE", 0, "OK"),
    (httpx.Response(308, headers={"Range": "bytes=0-126"}), "SESSION_INCOMPLETE", "SESSION_RANGE", 127, "OK"),
    (httpx.Response(308, headers={"Range": "bytes=1-15"}), "UNKNOWN", "INVALID_RANGE", None, "ERROR"),
    (httpx.Response(308, headers=[("Range", "bytes=0-10"), ("Range", "bytes=0-15")]),
     "UNKNOWN", "INVALID_RANGE", None, "ERROR"),
    (httpx.Response(308, headers={"Location": "https://example.invalid/other"}),
     "UNKNOWN", "SESSION_REDIRECT", None, "ERROR"),
    (httpx.Response(308, headers={"Range": "bytes=0-126", "Retry-After": "30"}),
     "UNKNOWN", "SESSION_RETRY_LATER", None, "OK"),
    (httpx.Response(201, json={"kind": "youtube#video", "id": VIDEO}),
     "UNKNOWN", "SESSION_UNCONFIRMED", None, "ERROR"),
])
def test_status_books_the_configured_probe_and_exposes_only_actionable_receipts(disc, response, state, reason, prefix, outcome):
    settings, engine, account, _ = disc
    attempt = replace(ATTEMPT, account_id=account.id)
    config = cfg(settings)
    rule = config.operations["videos.list"].model_copy(update={"units": 3})
    config = config.model_copy(update={
        "api": config.api.model_copy(update={"facts_version": "fixture-probe-cost"}),
        "operations": {**config.operations, "resumable.status": rule},
    })
    calls = []
    def handle(request):
        calls.append((request.method, str(request.url), request.content))
        with engine.connect() as conn:
            assert conn.execute(select(QuotaLedgerEntry.outcome, QuotaLedgerEntry.units)).one() == ("RESERVED", 3)
        return response
    reader = YouTubeRecoveryReader(attempt, session_uri=URI, access_token=FAKE_BEARER,
                                   transport=httpx.MockTransport(handle),
                                   quota=QuotaGuard(engine, config, "FIXTURE", account_id=account.id))
    observed = reconcile_unknown(attempt, reader, page_budget=1)
    assert (observed.state, observed.reason, observed.received_bytes) == (state, reason, prefix)
    assert calls == [("PUT", URI, b"")]
    with engine.connect() as conn:
        entry = conn.execute(select(QuotaLedgerEntry.id, QuotaLedgerEntry.operation, QuotaLedgerEntry.bucket,
                                    QuotaLedgerEntry.units, QuotaLedgerEntry.cost_source, QuotaLedgerEntry.http_status,
                                    QuotaLedgerEntry.outcome)).one()
    assert entry[1:] == ("resumable.status", rule.bucket, 3, "fixture-probe-cost", response.status_code, outcome)
    assert observed.read_quota_id == (entry.id if state == "SESSION_INCOMPLETE" else None)


@pytest.mark.parametrize("error,outcome,units", [
    (httpx.ConnectTimeout, "NOT_SENT", 0),
    (httpx.WriteTimeout, "ERROR", 1),
    (httpx.ReadTimeout, "ERROR", 1),
])
def test_uncertain_status_probe_counts_possible_dispatch_and_does_not_retry(disc, error, outcome, units):
    calls = []
    def unavailable(request):
        calls.append((request.method, request.content))
        raise error("synthetic failure")
    attempt, reader = build(disc, unavailable)
    observed = reconcile_unknown(attempt, reader, page_budget=1)
    assert (observed.state, observed.reason, observed.read_quota_id) == ("UNKNOWN", "READ_UNAVAILABLE", None)
    assert calls == [("PUT", b"")]
    with disc[1].connect() as conn:
        assert conn.execute(select(QuotaLedgerEntry.operation, QuotaLedgerEntry.outcome,
                                   QuotaLedgerEntry.units)).one() == ("resumable.status", outcome, units)


@pytest.mark.parametrize("encoding", ["gzip", "identity"])
def test_status_stream_size_and_encoding_are_bounded_before_json(disc, encoding):
    reads, closed = [], []
    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            if encoding == "gzip":
                reads.append(1)
                yield gzip.compress(b"{}")
            else:
                for block in range(18):
                    reads.append(block)
                    yield b" " * 65536

        def close(self):
            closed.append(True)

    attempt, reader = build(disc, lambda req: httpx.Response(
        308, stream=Stream(), headers={"Content-Encoding": encoding, "Range": "bytes=0-31"}))
    observed = reconcile_unknown(attempt, reader, page_budget=1)
    assert (observed.state, observed.reason, observed.received_bytes) == ("UNKNOWN", "INVALID_PROVIDER_EVIDENCE", None)
    assert reads == ([] if encoding == "gzip" else list(range(17)))
    assert closed == [True]
    with disc[1].connect() as conn:
        assert conn.execute(select(QuotaLedgerEntry.outcome, QuotaLedgerEntry.http_status,
                                   QuotaLedgerEntry.units)).one() == ("ERROR", 308, 1)


@pytest.mark.parametrize("case,expected", [
    ("exact", "REMOTE_VIDEO_FOUND"), ("changed description", "UNKNOWN"), ("other channel", "UNKNOWN"),
    ("other id", "UNKNOWN"), ("failed upload", "UNKNOWN"), ("duplicate", "UNKNOWN"),
    ("paged", "UNKNOWN"), ("absent item", "UNKNOWN"), ("malformed response", "UNKNOWN"),
])
def test_playlist_candidate_must_match_the_actual_video_resource(disc, case, expected):
    text = "Обзор 🎬 / EN\r\n  e\u0301  \n" + ATTEMPT.marker
    settings, engine, account, _ = disc
    attempt = replace(ATTEMPT, account_id=account.id, description_sha256=sha256_hex(text))
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", account_id=account.id)
    calls = []
    def read(request):
        calls.append((request.method, request.url.path))
        assert request.url.params["id"] == VIDEO and not request.content
        assert request.headers["authorization"] == "Bearer " + FAKE_BEARER
        resource = video()
        resource["snippet"]["description"] = text
        data = {"items": [resource]}
        if case == "changed description":
            resource["snippet"]["description"] = text.replace("\r\n", "\n")
        elif case == "other channel":
            resource["snippet"]["channelId"] = "UC" + "z" * 22
        elif case == "other id":
            resource["id"] = "12345678901"
        elif case == "failed upload":
            resource["status"]["uploadStatus"] = "rejected"
        elif case == "duplicate":
            data["items"].append(resource)
        elif case == "paged":
            data["nextPageToken"] = "next"
        elif case == "absent item":
            data["items"] = []
        elif case == "malformed response":
            data = {"items": {}}
        return httpx.Response(200, json=data)
    reader = YouTubeRecoveryReader(attempt, session_uri=None, access_token=FAKE_BEARER,
                                   transport=httpx.MockTransport(read), quota=guard)
    observation = reader.verify_marked_video(attempt, VIDEO)
    assert observation.state == expected
    assert observation.video_id == (VIDEO if case == "exact" else None)
    assert bool(observation.read_quota_id) == (case == "exact")
    assert calls == [("GET", "/youtube/v3/videos")]
    assert ledger(engine) == [("videos.list", "ERROR" if case == "malformed response" else "OK", account.id)]


@pytest.mark.parametrize("page", [
    {"items": [listed()], "nextPageToken": None},
    {"items": [listed()], "nextPageToken": "bad\npage"},
    {"items": [listed()] + [listed(marker="ordinary")] * 50},
    {"items": [listed(), listed()]},
])
def test_inconsistent_uploads_page_cannot_establish_a_unique_match(disc, page):
    calls = []
    def read(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=page)
    attempt, reader = build(disc, read, uri=None)
    evidence = reconcile_unknown(attempt, reader, page_budget=2)
    assert evidence.state == "UNKNOWN" and evidence.video_id is None
    assert calls == ["/youtube/v3/playlistItems"]
