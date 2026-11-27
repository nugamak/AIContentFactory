"""Isolated media custody and protocol checks. Every request uses an in-process mock transport."""
import hashlib
import os

import httpx
import pytest

from factory.backend.pipeline.storage import MediaPaths, UnsafePath
from factory.backend.review.service import ReviewError
from factory.backend.services import youtube_upload_chunks as chunks
from test_s3_youtube_recovery_reader import FAKE_BEARER, URI

ACCOUNT = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
CHANNEL = "UC" + "x" * 22
VIDEO = {"kind": "youtube#video", "id": "a2345678901", "snippet": {"channelId": CHANNEL},
         "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}}


def test_hash_bound_snapshot_survives_source_rewrite_and_supports_partial_ack(tmp_path, monkeypatch):
    assert chunks.CHUNK_SIZE % (256 * 1024) == 0
    unit = 256 * 1024
    monkeypatch.setattr(chunks, "CHUNK_SIZE", unit)
    content = bytes(range(256)) * (2 * 1024) + b"tail"
    paths = MediaPaths(tmp_path)
    source = paths.resolve_rel(ACCOUNT, "runs/master.mp4")
    source.parent.mkdir(parents=True)
    source.write_bytes(content)
    times = source.stat()
    expected = hashlib.sha256(content).hexdigest()
    with chunks.verified_master(paths, ACCOUNT, "runs/master.mp4", len(content), expected) as master:
        source.write_bytes(b"X" * len(content))
        os.utime(source, ns=(times.st_atime_ns, times.st_mtime_ns))
        assert chunks.read_chunk(master, 0, len(content)) == content[:unit]
        assert chunks.read_chunk(master, unit - 7, len(content)) == content[unit - 7:2 * unit - 7]
        assert chunks.read_chunk(master, 2 * unit, len(content)) == b"tail"
    assert master.closed
    with pytest.raises(ReviewError) as refused:
        with chunks.verified_master(paths, ACCOUNT, "runs/master.mp4", len(content), expected):
            pytest.fail("Changed bytes became eligible for sending")
    assert refused.value.code == "RENDER_UNAVAILABLE"
    with pytest.raises(UnsafePath):
        with chunks.verified_master(paths, ACCOUNT, "../outside.mp4", len(content), expected):
            pytest.fail("An uncontained source was opened")


def test_can_cancel_during_snapshot_before_any_wire(tmp_path, monkeypatch):
    monkeypatch.setattr(chunks, "CHUNK_SIZE", 256 * 1024)
    paths = MediaPaths(tmp_path)
    source = paths.resolve_rel(ACCOUNT, "runs/master.mp4")
    source.parent.mkdir(parents=True)
    content = b"Q" * (chunks.CHUNK_SIZE + 1)
    source.write_bytes(content)
    checks = []

    def check():
        checks.append(1)
        if len(checks) == 2:
            raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        with chunks.verified_master(paths, ACCOUNT, "runs/master.mp4", len(content),
                                    hashlib.sha256(content).hexdigest(), check_cancelled=check):
            pytest.fail("Cancelled input became eligible")
    assert len(checks) == 2


def put(wire, start=0, total=5, content=b"final"):
    return chunks.send_chunk(httpx.MockTransport(wire), URI, FAKE_BEARER, start=start, total=total,
                             content=content, channel_id=CHANNEL)


@pytest.mark.parametrize("changes", [
    {"session_uri": "https://example.invalid/upload?upload_id=wrong"}, {"access_token": "a\r\nb"},
    {"start": -1}, {"total": 0}, {"content": b""}, {"channel_id": "other"},
    {"total": chunks.CHUNK_SIZE + 1},
])
def test_invalid_media_request_stays_off_transport(changes):
    args = dict(session_uri=URI, access_token=FAKE_BEARER, start=0, total=5, content=b"final", channel_id=CHANNEL)
    with pytest.raises(ValueError):
        chunks.send_chunk(httpx.MockTransport(lambda _: pytest.fail("Invalid send reached transport")),
                          **(args | changes))


def test_exact_put_accepts_only_provider_progress_and_bound_final_receipt(monkeypatch):
    unit = 256 * 1024
    monkeypatch.setattr(chunks, "CHUNK_SIZE", unit)
    total = unit + 32
    body = b"x" * unit
    views = []

    def first(req):
        assert req.method == "PUT" and str(req.url) == URI
        assert req.headers["Authorization"] == "Bearer " + FAKE_BEARER
        assert req.headers["content-type"] == "video/mp4" and req.headers["content-length"] == str(unit)
        assert req.headers["content-range"] == f"bytes 0-{unit - 1}/{total}"
        assert req.content == body
        views.append(req.headers["content-range"])
        return httpx.Response(308, headers={"Range": f"bytes=0-{unit - 8}"})

    got = put(first, 0, total, body)
    assert (got.status, got.received_bytes, got.body) == (308, unit - 7, None)

    def finish(req):
        assert req.content == body[-7:] + b"Y" * 32
        assert req.headers["content-range"] == f"bytes {unit - 7}-{total - 1}/{total}"
        views.append(req.headers["content-range"])
        return httpx.Response(201, json=VIDEO)

    accepted = put(finish, got.received_bytes, total, body[-7:] + b"Y" * 32)
    assert (accepted.status, accepted.received_bytes, accepted.body) == (201, None, VIDEO)
    assert len(views) == 2


@pytest.mark.parametrize(("status", "headers", "body"), [
    (308, {}, None), (308, {"Range": "bytes=1-7"}, None), (308, {"Range": "bytes=0-4"}, None),
    (308, {"Range": "bytes=0-2", "Location": URI}, None),
    (308, {"Range": "bytes=0-2", "Retry-After": "120"}, None), (503, {}, None), (307, {"Location": URI}, None),
    (201, {}, {**VIDEO, "snippet": {"channelId": "UC" + "z" * 22}}), (200, {}, {}),
])
def test_ambiguous_reply_never_retries_or_leaks(status, headers, body, caplog, capsys):
    requests = []

    def wire(request):
        requests.append(request)
        return httpx.Response(status, headers=headers, json=body)

    with pytest.raises(ReviewError) as err:
        put(wire)
    assert err.value.code == "CHUNK_OUTCOME_UNKNOWN" and len(requests) == 1
    assert all(v not in str(err.value) + caplog.text + capsys.readouterr().err for v in (URI, FAKE_BEARER))


def test_lost_response_cannot_resend_or_disclose_session_and_bearer(caplog, capsys):
    requests = []

    def wire(request):
        requests.append(request)
        raise httpx.ReadTimeout(URI + FAKE_BEARER, request=request)

    with pytest.raises(chunks.ChunkOutcomeUnknown) as err:
        put(wire)
    assert err.value.code == "CHUNK_OUTCOME_UNKNOWN" and len(requests) == 1
    assert err.value.http_status is None and err.value.ledger_outcome == "ERROR"
    assert all(v not in str(err.value) + caplog.text + capsys.readouterr().err for v in (URI, FAKE_BEARER))


@pytest.mark.parametrize(("status", "reason", "outcome"), [
    (403, "quotaExceeded", "QUOTA_EXCEEDED"), (403, "forbidden", "ERROR"), (429, "rateLimitExceeded", "ERROR"),
    (503, "backendError", "ERROR"),
])
def test_provider_refusal_preserves_safe_quota_evidence(status, reason, outcome):
    with pytest.raises(chunks.ChunkOutcomeUnknown) as err:
        put(lambda _: httpx.Response(status, json={
            "error": {"message": FAKE_BEARER + URI, "errors": [{"reason": reason}]},
        }))
    assert (err.value.http_status, err.value.ledger_outcome) == (status, outcome)
    assert URI not in str(err.value) and FAKE_BEARER not in str(err.value)


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout])
def test_only_connection_setup_failure_is_known_unspent(failure):
    def wire(request):
        raise failure(URI, request=request)

    with pytest.raises(chunks.ChunkOutcomeUnknown) as err:
        put(wire)
    assert (err.value.http_status, err.value.ledger_outcome) == (None, "NOT_SENT")
    assert URI not in str(err.value)


def test_transport_failure_while_reading_an_http_response_keeps_booked_units():
    class BrokenBody(httpx.SyncByteStream):
        def __iter__(self):
            yield b"{"
            raise httpx.ConnectError(URI)

    with pytest.raises(chunks.ChunkOutcomeUnknown) as err:
        put(lambda _: httpx.Response(201, stream=BrokenBody()))
    assert (err.value.http_status, err.value.ledger_outcome) == (201, "ERROR")


@pytest.mark.parametrize("reply", ["past_range", "regressed", "premature_final", "oversized_body"])
def test_unearned_progress_or_completion_is_never_accepted(monkeypatch, reply):
    unit = 256 * 1024
    monkeypatch.setattr(chunks, "CHUNK_SIZE", unit)
    size = 3 * unit

    def wire(_):
        if reply == "past_range":
            return httpx.Response(308, headers={"Range": f"bytes=0-{2 * unit}"})
        if reply == "regressed":
            return httpx.Response(308, headers={"Range": f"bytes=0-{unit - 1}"})
        if reply == "oversized_body":
            return httpx.Response(200, content=b" " * (1024 * 1024 + 1))
        return httpx.Response(201, json=VIDEO)

    with pytest.raises(ReviewError) as err:
        put(wire, 2 * unit if reply == "oversized_body" else unit, size, b"Z" * unit)
    assert err.value.code == "CHUNK_OUTCOME_UNKNOWN"
