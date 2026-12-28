"""An independent HTTP peer for §P. No saved host, secret or external media on the wire."""
import json
import re
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from factory.backend.creative import muse
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.jobs.states import ResourceClass
from factory.backend.settings import Settings
from factory.backend.workers.runner import Worker
from test_pipeline_prepare import tools_or_skip
from test_studio_muse import ROOT, UI, execute, media_settings, ok, studio
from test_studio_muse_failure import POLICY, ledger, refuse
from test_studio_muse_source import source_bytes, submit
from test_studio_server_model import ORIGIN, register, save

OP = "video_offline_fixture"
BASE = "/v1/videos"
STATUS = BASE + "/" + OP
CONTENT = STATUS + "/content"
BODY = dict(model="demo/video-v1", prompt="Same shot", duration=15, ratio="9:16", resolution="720p")


@pytest.fixture(scope="module")
def moving_signal(tmp_path_factory):
    ctx = SimpleNamespace(attempt_dir=tmp_path_factory.mktemp("signal"), cancel=None)
    return muse._sample(ctx, tools_or_skip(Settings()), OP)


@pytest.fixture
def peer(monkeypatch):
    # The peer, not the client or audit log, counts every request, including a lost ack.
    calls = []
    errors = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *args):
            pass

        def serve(self):
            calls.append((self.command, self.path))
            self.close_connection = True
            try:
                assert not any(h in self.headers for h in ("Authorization", "Cookie", "Proxy-Authorization"))
                assert self.headers["Accept-Encoding"] == "identity"
                if self.command == "POST":
                    assert self.path == BASE and len(calls) == 1
                    assert self.headers.get_content_type() == "application/json"
                    assert json.loads(self.rfile.read(int(self.headers["Content-Length"]))) == self.server.body
                    self.server.key = self.headers["Idempotency-Key"]
                    assert re.fullmatch("[a-f0-9]{64}", self.server.key)
                    assert self.server.record("create", OP)
                    if self.server.lose_ack:
                        return  # Close TCP before any response headers.
                    status = "queued"
                else:
                    assert self.path in (STATUS, CONTENT) and "Idempotency-Key" not in self.headers
                    self.server.receipts.append(self.server.before_get())
                    if self.path == CONTENT:
                        assert self.server.record("content", OP)
                        self.send_media()
                        return
                    assert self.server.record("status", OP)
                    status = "completed"
                row = dict(id=OP, model=self.server.body["model"], object="video", status=status,
                           request_key=self.server.key, seconds="15", size="720x1280")
                if self.command == "GET":
                    row.update(self.server.status_changes)
                body = json.dumps(row).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            except Exception as exc:
                errors.append(exc)

        do_GET = do_POST = serve

        def send_media(self):
            data = self.server.media
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            headers = {"X-Operation-ID": OP, "X-Request-Key": self.server.key,
                       "X-Content-SHA256": sha256(data).hexdigest()}
            for name, value in (headers | self.server.header_changes).items():
                self.send_header(name, value)
            self.send_header("Connection", "close")
            if self.server.interrupt and calls.count(("GET", CONTENT)) == 1:
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data[:len(data) // 2])
                return
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for offset in range(0, len(data), 16381):
                part = data[offset:offset + 16381]
                self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")

    wire = httpx.HTTPTransport(trust_env=False, retries=0)
    with HTTPServer(("127.0.0.1", 0), Handler) as httpd, wire as transport:
        httpd.lose_ack = False
        httpd.interrupt = False
        httpd.status_changes = {}
        httpd.header_changes = {}
        httpd.body = BODY.copy()
        httpd.receipts = []
        httpd.calls = calls
        paths = {ORIGIN + path: path for path in (BASE, STATUS, CONTENT)}

        def bridge(request):
            # No URL joining or forwarding to a configurable destination.
            url = f"http://127.0.0.1:{httpd.server_port}" + paths[str(request.url)]
            headers = [(k, v) for k, v in request.headers.multi_items() if k != "host"]
            local = httpx.Request(request.method, url, headers=headers, content=request.content,
                                  extensions=request.extensions)
            return transport.handle_request(local)  # Stream through the production read limits.

        httpd.original = muse.simulator

        def simulator(ctx, tools, inputs, record, *, server, request_key):
            httpd.before_get = lambda: ledger(ctx.engine, ctx.lease.job_id)
            httpd.record = record  # Preserve the existing offline acceptance journal.
            return httpx.MockTransport(bridge)

        monkeypatch.setattr(muse, "simulator", simulator)
        thread = Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()
            assert not errors, errors


def test_lost_http_ack_never_reposts(studio, migrated, peer):
    api, db = studio
    peer.lose_ack = True
    url, pin = save(api, register(api))
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    execute(migrated, db, job)
    db.dispose()
    stopped = ok(api.get(url))
    assert stopped["phase"] == "OUTCOME_UNKNOWN" and not stopped["operation_id"]
    assert not stopped["review"] and not stopped["master"]
    assert stopped["counts"] == dict(create=1, status=0, content=0)
    call = ledger(db, job)
    assert (call.provider, call.state, call.provider_meta) == ("server-video-mock", "OUTCOME_UNKNOWN", None)
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == stopped
    assert peer.calls == [("POST", BASE)]


def test_broken_http_download_resumes_get_to_exact_review(studio, migrated, peer, moving_signal):
    api, db = studio
    peer.media = moving_signal
    peer.interrupt = True
    url, pin = save(api, register(api))
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    settings = media_settings(migrated)
    Worker(settings, db, ResourceClass.CPU, max_jobs=1, idle_exit_s=2).run()
    reads = [("GET", STATUS), ("GET", CONTENT)]
    assert peer.calls == [("POST", BASE)] + reads
    waiting = ok(api.get(url))
    assert waiting["operation_id"] == OP and waiting["state"] == "RETRY_SCHEDULED"
    assert waiting["poll_wait"]["reason"] == "READ_FAILED"
    assert not waiting["review"] and not waiting["master"]
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id).where(Artifact.id == job))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
        assert peer.key == conn.scalar(select(Job.idempotency_key).where(Job.id == job))

    db.dispose()
    # A fresh worker finds the due job, renders and completes it without Studio
    # intervention or moving the retry timestamp in the database.
    Worker(settings, db, ResourceClass.CPU, max_jobs=3, idle_exit_s=settings.retry_base_s + 6).run()
    assert source_bytes(db, migrated, job) == peer.media
    with db.connect() as conn:
        assert conn.execute(select(Job.state).where(Job.stage == "s2.approval_render")).scalar_one() == "COMPLETED"
        producer = conn.scalar(select(Artifact.producer).where(Artifact.id == job))
        assert producer == dict(method="SERVER_VIDEO_MOCK", job_id=job, operation_id=OP)
    db.dispose()
    ready = ok(api.get(url))
    assert ready["phase"] == "READY" and ready["operation_id"] == OP
    assert ready["counts"] == dict(create=1, status=2, content=2)
    call = ledger(db, job)
    assert (call.provider, call.model, call.state) == ("server-video-mock", BODY["model"], "SUCCESS")
    assert call.subject_key == peer.key and call.output_sha256 == sha256(peer.media).hexdigest()
    assert len(peer.receipts) == 4
    for saved in peer.receipts:
        assert (saved.id, saved.job_id, saved.account_id) == (call.id, job, ready["account_id"])
        assert saved.provider_meta["id"] == OP and saved.subject_key == peer.key
    with db.connect() as conn:
        snapshot = conn.scalar(select(PipelineRun.config_snapshot).where(PipelineRun.id == ready["review"]["run_id"]))
        assert snapshot["whole"] == dict(method="SERVER_VIDEO_MOCK", job_id=job, recipe_sha256=pin["sha256"])
    item, master = ready["review"]["item_id"], ready["master"]
    path = f"/api/accounts/gaming/content-items/{item}"
    assert ok(api.get(path + "/edit"))["offline_test"] is True
    download = path + "/approval-renders/" + master["id"]
    response = api.get(download)
    assert response.status_code == 200 and sha256(response.content).hexdigest() == master["sha256"]
    assert api.get(download.replace("gaming", "food")).status_code == 404
    assert peer.calls == [("POST", BASE)] + reads * 2


@pytest.mark.parametrize("field", ["id", "request_key", "X-Operation-ID", "X-Request-Key", "X-Content-SHA256"])
def test_wrong_http_receipt_never_reaches_review(studio, migrated, peer, moving_signal, field):
    api, db = studio
    peer.media = moving_signal
    content = field.startswith("X-")
    changes = peer.header_changes if content else peer.status_changes
    changes[field] = "video_other" if field in ("id", "X-Operation-ID") else "0" * 64
    url, pin = save(api, register(api))
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    execute(migrated, db, job)
    db.dispose()
    info = ok(api.get(url))
    assert (info["state"], info["phase"], info["operation_id"]) == ("FAILED", "CHECK_REQUIRED", OP)
    assert not any(info[k] for k in ("master", "review", "source_sha256", "recheck"))
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert peer.calls == [("POST", BASE), ("GET", STATUS)] + [("GET", CONTENT)] * int(content)
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id))
        error = conn.scalar(select(Job.last_error).where(Job.id == job))
        assert error.endswith("SERVER_CONTENT_MISMATCH" if content else "MUSE_OPERATION_CHANGED")


def test_server_cannot_inherit_muse_refusal_semantics(studio, migrated, peer, monkeypatch):
    api, db = studio
    peer.body["model"] = muse.MODEL
    peer.status_changes = dict(status="failed", error=POLICY)
    url, pin = save(api, register(api, model=muse.MODEL))
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    execute(migrated, db, job)
    with monkeypatch.context() as patch:
        patch.setattr(muse, "simulator", peer.original)
        refuse(patch, POLICY)
        ok(api.post(ROOT + "/connect", headers=UI))
        other, second_pin, second = submit(api, BODY["prompt"])
        execute(migrated, db, second)
    db.dispose()
    server, meta = ledger(db, job), ledger(db, second)
    assert (meta.provider, meta.state, meta.error_class) == ("meta-muse-mock", "DEFINITE_FAILURE", "REJECTED")
    assert server.model == meta.model and server.prompt_sha256 == meta.prompt_sha256
    assert server.provider == "server-video-mock" and server.state == "SUBMITTING"
    assert not server.success and server.finished_at is server.error_class is server.output_sha256 is None
    assert server.subject_key != meta.subject_key and server.provider_meta["id"] == OP != meta.provider_meta["id"]
    with db.connect() as conn:
        assert conn.scalar(select(Job.last_error).where(Job.id == job)).endswith("MUSE_RESULT_MISMATCH")
    for path, body, expected in ((url, pin, job), (other, second_pin, second)):
        state = ok(api.get(path))
        assert state["state"] == "FAILED" and state["phase"] == "CHECK_REQUIRED"
        assert not state["review"] and not state["master"]
        assert state["counts"] == dict(create=1, status=1, content=0)
        assert ok(api.post(path + "/run", headers=UI, json=body))["job_id"] == expected
        assert api.post(f"/api/queue/jobs/{expected}/retry", headers=UI).status_code == 409
        repeat = dict(body, job_id=expected, operation_id=state["operation_id"])
        assert api.post(path + "/recheck", headers=UI, json=repeat).status_code == 409
        assert ok(api.get(path)) == state
    assert peer.calls == [("POST", BASE), ("GET", STATUS)]
