"""Real FFmpeg master, original business job and SQLite. Google and credentials are isolated fixtures."""
import multiprocessing
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from sqlalchemy import select

from factory.backend.core.process import current_identity
from factory.backend.database.base import make_engine
from factory.backend.database.models import PublicationAttempt, YouTubeTransfer
from factory.backend.discovery.config import youtube_config
from factory.backend.jobs.queue import JobQueue
from factory.backend.review import render
from factory.backend.review.service import ReviewError
from factory.backend.services.youtube_upload_chunks import CHUNK_SIZE
from factory.backend.services.youtube_upload_credential import VerifiedUploadCredential
from factory.backend.services.youtube_upload_sessions import UploadSessions
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.private_upload import PrivateUploadWorker
from master_helpers import file_of
from test_s3_bound_upload_sessions import FAKE_BEARER, URI, ledger
from test_s3_publication_attempts import approved, media, prepare_env, prepared, s2, scenario
from test_s3_publication_readiness import set_rights
from test_s3_youtube_upload_initiation import private_job


@pytest.fixture(autouse=True)
def multichunk_master(monkeypatch):
    # A valid MP4 free box makes the real rendered master span two protocol chunks.
    # It is included before the normal probe, digest, artifact commit and approval.
    render_frame = render._Attempt._render
    def padded(self, runtime, source, out, *args):
        render_frame(self, runtime, source, out, *args)
        with out.open("ab") as stream:
            stream.write(CHUNK_SIZE.to_bytes(4, "big") + b"free")
            stream.write(bytes(CHUNK_SIZE - 8))
    monkeypatch.setattr(render._Attempt, "_render", padded)


def config(settings, status=True):
    cfg = youtube_config(settings.configs_dir)
    if status:
        sample = cfg.operations["videos.list"]
        return cfg.model_copy(update={"operations": {**cfg.operations, "resumable.status": sample, "resumable.chunk": sample}})
    return cfg


def sender(settings, engine, grant, vault, handle, *, status=True):
    credential = VerifiedUploadCredential(grant, FAKE_BEARER, time.monotonic() + 3600)
    return PrivateUploadWorker(settings, UploadSessions(engine, vault=vault), credential,
                               transport=httpx.MockTransport(handle), quota_config=config(settings, status))


def invoke(worker, lease):
    ctx = JobContext(lease, worker.settings, worker.engine, lease.worker_uuid, current_identity())
    assert lease.stage not in load_handlers()
    return load_handlers(private_upload=worker)[lease.stage](ctx)


def cursor(engine):
    with engine.connect() as conn:
        return conn.execute(select(YouTubeTransfer.acknowledged, YouTubeTransfer.dispatched_end, YouTubeTransfer.stopped)).one()


def ids(engine):
    with engine.connect() as conn:
        return conn.execute(select(PublicationAttempt.publication_id, PublicationAttempt.quota_id)).one()


class Channel:
    def __init__(self, content, channel_id):
        self.master, self.channel_id = content, channel_id
        self.received = bytearray()
        self.calls = []
        self.after = None

    def __call__(self, req):
        if req.method == "POST":
            self.calls.append("POST")
            assert self.calls == ["POST"]
            return httpx.Response(200, headers={"Location": URI})
        assert str(req.url) == URI and req.method == "PUT"
        start = len(self.received)
        if req.content:
            assert req.headers["Content-Range"] == f"bytes {start}-{start + len(req.content) - 1}/{len(self.master)}"
            assert req.content == self.master[start:start + len(req.content)]
            self.calls.append((start, len(req.content)))
            self.received.extend(req.content)
            if self.after:
                self.after()
        else:
            assert req.headers["Content-Range"] == f"bytes */{len(self.master)}"
            self.calls.append("status")
        if len(self.received) == len(self.master):
            return httpx.Response(201, json={"kind": "youtube#video", "id": "video123456",
                    "snippet": {"channelId": self.channel_id}, "status": {"uploadStatus": "uploaded"}})
        return httpx.Response(308, headers={"Range": f"bytes=0-{len(self.received)-1}"} if self.received else {})


@pytest.fixture
def channel(s2, private_job, approved):
    provider = Channel(file_of(s2, approved[2]).read_bytes(), private_job[0].channel_id)
    assert CHUNK_SIZE < len(provider.master) < 2 * CHUNK_SIZE
    return provider


def test_default_unknown_status_cost_prevents_initial_post(s2, private_job, channel):
    grant, lease, _, vault, _ = private_job
    with pytest.raises(ReviewError) as denied:
        invoke(sender(s2.settings, s2.engine, grant, vault, channel, status=False), lease)
    assert denied.value.code == "RECOVERY_QUOTA_UNCONFIGURED"
    assert channel.calls == [] and ledger(s2.engine) == []
    with s2.engine.connect() as conn:
        assert conn.scalar(select(PublicationAttempt.job_id)) is None


def test_worker_transfers_approved_bytes_and_finishes_original_job(s2, private_job, channel):
    grant, lease, _, vault, _ = private_job
    publishing = sender(s2.settings, s2.engine, grant, vault, channel)
    result = invoke(publishing, lease)
    assert result["video_id"] == "video123456"
    assert JobQueue(s2.engine).complete(lease, result).value == "COMPLETED"
    assert channel.received == channel.master
    assert cursor(s2.engine) == (len(channel.master), len(channel.master), False)
    assert ledger(s2.engine) == [("videos.insert", "OK", 1), ("resumable.chunk", "OK", 1), ("resumable.chunk", "OK", 1)]
    assert publishing.resume(*ids(s2.engine), actor="user:operator").reason == "EXISTING_RECEIPT"
    assert channel.calls == ["POST", (0, CHUNK_SIZE), (CHUNK_SIZE, len(channel.master) - CHUNK_SIZE)]


@pytest.mark.parametrize("resolution", ["continue", "retry-after", "no-price", "contradiction", "premature-final", "expired", "rights", "cancel"])
def test_lost_ack_only_resumes_proven_original_prefix(s2, private_job, channel, resolution):
    grant, lease, _, vault, _ = private_job
    def dropped():
        raise httpx.ReadTimeout("simulated lost ACK")
    channel.after = dropped
    worker = sender(s2.settings, s2.engine, grant, vault, channel)
    with pytest.raises(ReviewError, match="original upload session"):
        invoke(worker, lease)
    queue = JobQueue(s2.engine)
    assert queue.release_owned_by(lease.worker_uuid, reason="lost worker") == [lease.job_id]
    assert cursor(s2.engine) == (0, CHUNK_SIZE, False)
    binding = ids(s2.engine)
    if resolution == "continue":
        from tests.loopback_client import TestClient
        from factory.backend.api.app import create_app
        path = f"/api/accounts/gaming/queue/jobs/{lease.job_id}/youtube-transfer"
        before = ledger(s2.engine)
        with TestClient(create_app(s2.settings)) as api:
            assert api.get(path.replace("gaming", "food")).status_code == 404
            response = api.get(path)
            assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
            body = response.json()
            assert body["job_id"] == lease.job_id and body["pinned"] and not body["stopped"]
            assert (body["acknowledged"], body["dispatched_end"], body["total_bytes"]) == (0, CHUNK_SIZE, len(channel.master))
            assert body["missing_operations"] == ["resumable.status", "resumable.chunk"]
            assert body["upload_bucket"]["used"] == 1
            assert URI not in response.text and FAKE_BEARER not in response.text
        assert ledger(s2.engine) == before
    channel.after = None
    if resolution == "rights":
        set_rights(s2, "UNKNOWN", None, None)
    if resolution == "cancel":
        assert not queue.cancel(lease.job_id)
    def answer(req):
        if not req.content and resolution == "retry-after":
            channel.calls.append("status")
            return httpx.Response(308, headers={"Range": f"bytes=0-{CHUNK_SIZE - 1}", "Retry-After": "120"})
        if not req.content and resolution == "premature-final":
            channel.calls.append("status")
            return httpx.Response(201, json={"kind": "youtube#video", "id": "video123456",
                "snippet": {"channelId": grant.channel_id}, "status": {"uploadStatus": "uploaded"}})
        if not req.content and resolution in ("contradiction", "expired"):
            channel.calls.append("status")
            return (httpx.Response(308, headers={"Range": f"bytes=0-{CHUNK_SIZE + 1}"})
                    if resolution == "contradiction" else httpx.Response(404))
        return channel(req)
    worker = sender(s2.settings, s2.engine, grant, vault, answer, status=resolution != "no-price")
    if resolution == "rights":
        with pytest.raises(ReviewError) as denied:
            worker.resume(*binding, actor="user:operator")
        assert denied.value.code == "RIGHTS_UNKNOWN"
    else:
        result = worker.resume(*binding, actor="user:operator")
        if resolution == "continue":
            assert result.video_id == "video123456" and channel.received == channel.master
            with TestClient(create_app(s2.settings)) as api:
                assert api.get(path).status_code == 404
            assert queue.get(lease.job_id)["state"] == "COMPLETED"
            assert channel.calls == ["POST", (0, CHUNK_SIZE), "status", (CHUNK_SIZE, len(channel.master) - CHUNK_SIZE)]
            assert ledger(s2.engine) == [("videos.insert", "OK", 1), ("resumable.chunk", "ERROR", 1),
                                         ("resumable.status", "OK", 1), ("resumable.chunk", "OK", 1)]
            return
        assert result.state == "UNKNOWN"
        if resolution == "retry-after":
            assert result.reason == "SESSION_RETRY_LATER"
    assert queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
    assert channel.calls == ["POST", (0, CHUNK_SIZE)] + ([] if resolution in ("cancel", "no-price") else ["status"])
    assert queue.lease("replacement", "PUB") is None


def test_cancel_inflight_parks_original_job_and_stops_next_range(s2, private_job, channel):
    grant, lease, _, vault, _ = private_job
    queue = JobQueue(s2.engine)
    channel.after = lambda: queue.cancel(lease.job_id)
    worker = sender(s2.settings, s2.engine, grant, vault, channel)
    with pytest.raises(ReviewError) as stopped:
        invoke(worker, lease)
    assert stopped.value.code == "TRANSFER_STOPPED" and queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
    assert cursor(s2.engine) == (CHUNK_SIZE, CHUNK_SIZE, True)
    assert worker.resume(*ids(s2.engine), actor="user:operator").reason == "TRANSFER_STOPPED"
    assert channel.calls == ["POST", (0, CHUNK_SIZE)]


@pytest.mark.parametrize(("failure", "expected", "units"), [
    ("connect", "NOT_SENT", 0), ("exhausted", "QUOTA_EXCEEDED", 1),
])
def test_chunk_reservation_tracks_actual_transport_outcome(s2, private_job, channel, failure, expected, units):
    grant, lease, _, vault, _ = private_job
    def receive(req):
        if req.method == "POST":
            return channel(req)
        assert req.content and cursor(s2.engine) == (0, CHUNK_SIZE, False)
        assert ledger(s2.engine)[-1] == ("resumable.chunk", "RESERVED", 1)
        if failure == "connect":
            raise httpx.ConnectTimeout("fixture connect")
        return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
    with pytest.raises(ReviewError) as stopped:
        invoke(sender(s2.settings, s2.engine, grant, vault, receive), lease)
    assert stopped.value.code == "CHUNK_OUTCOME_UNKNOWN"
    assert JobQueue(s2.engine).fail(lease, stopped.value).value == "PUBLISH_STATUS_UNKNOWN"
    assert ledger(s2.engine) == [("videos.insert", "RESERVED", 1), ("resumable.chunk", expected, units)]
    assert cursor(s2.engine) == (0, CHUNK_SIZE, False)


class FileVault:
    def __init__(self, path):
        self.path = path

    def read(self, locator, kind):
        return self.path.read_text() if self.path.exists() else None

    def write(self, locator, kind, value):
        self.path.write_text(value)


def killed_sender(settings, grant, lease, vault_file, remote_file, phase):
    engine = make_engine(settings.db_url)
    def receive(req):
        if req.method == "POST":
            return httpx.Response(200, headers={"Location": URI})
        if phase == "before-media":
            os._exit(74)  # durable range is booked, but the server received zero bytes
        with remote_file.open("ab") as stream:
            stream.write(req.content)
        received = remote_file.stat().st_size
        if phase == "after-first" or received != CHUNK_SIZE:
            os._exit(74)  # server consumed the request; worker never recorded an ACK
        return httpx.Response(308, headers={"Range": f"bytes=0-{received-1}"})
    invoke(sender(settings, engine, grant, FileVault(vault_file), receive), lease)


@pytest.mark.parametrize("phase", ["before-media", "after-first", "after-final"])
def test_process_exit_then_concurrent_recovery_uses_one_session(s2, private_job, channel, tmp_path, phase):
    grant, lease, *_ = private_job
    vault_file, remote_file = tmp_path / "fixture-vault", tmp_path / "server-bytes"
    child = multiprocessing.get_context("spawn").Process(target=killed_sender,
            args=(s2.settings, grant, lease, vault_file, remote_file, phase))
    child.start()
    try:
        child.join(60)
        assert child.exitcode == 74
    finally:
        if child.is_alive():
            child.terminate()
            child.join(10)
        child.close()
    channel.received = bytearray(remote_file.read_bytes() if remote_file.exists() else b"")
    assert channel.received == channel.master[:len(channel.received)]
    expected_size = {"before-media": 0, "after-first": CHUNK_SIZE, "after-final": len(channel.master)}
    assert len(channel.received) == expected_size[phase]
    original = ids(s2.engine)
    queue = JobQueue(s2.engine)
    assert queue.release_owned_by(lease.worker_uuid, reason="fixture crash") == [lease.job_id]
    assert queue.lease("replacement", "PUB") is None
    entered, release = Event(), Event()
    def receive(req):
        if not req.content:
            entered.set()
            assert release.wait(15)
        return channel(req)
    restarted = sender(s2.settings, s2.engine, grant, FileVault(vault_file), receive)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(restarted.resume, *original, actor="user:operator")
        try:
            assert entered.wait(15)
            with pytest.raises(ReviewError) as busy:
                restarted.resume(*original, actor="user:other")
            assert busy.value.code == "TRANSFER_BUSY"
        finally:
            release.set()
        assert first.result(timeout=35).video_id == "video123456"
    expected_calls = ["status"]
    if phase == "before-media":
        expected_calls.append((0, CHUNK_SIZE))
    if phase != "after-final":
        expected_calls.append((CHUNK_SIZE, len(channel.master) - CHUNK_SIZE))
    assert channel.calls == expected_calls
    assert queue.get(lease.job_id)["state"] == "COMPLETED" and channel.received == channel.master
    assert cursor(s2.engine) == (len(channel.master), len(channel.master), False)
    assert ledger(s2.engine)[0] == ("videos.insert", "RESERVED" if phase == "after-final" else "OK", 1)
