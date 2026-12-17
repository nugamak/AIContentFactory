"""Operator X publications against SQLite, a rendered master and an in-process HTTP provider."""

import json
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from email.parser import BytesParser
from email.policy import default
from threading import Event
from types import SimpleNamespace

import httpx
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select, update

from factory.backend.api.app import create_app
from factory.backend.core.ids import utcnow
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.migrate import upgrade
from factory.backend.database.models import Account, Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import InvalidTransition
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services import x_publication as pilot
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.x_wire import XClient
from factory.backend.settings import PROJECT_ROOT, Settings
from master_helpers import file_of, flip, harness, media, rendered
from test_pipeline_prepare import media_settings
from test_s2_approval import approve, decisions_of
from test_s3_publication_readiness import set_rights


USER = "14564183"
MEDIA = "1895111111111111111"
POST = "1895222222222222222"
TEXT = "Original test master / Оригинальный ролик"


class MockX:
    """The only transport used by execute. Callbacks run after the simulated remote effect."""

    def __init__(self):
        self.user = USER
        self.calls = []
        self.uploads = []
        self.posts = []
        self.processing = None
        self.status_info = {"state": "succeeded"}
        self.after = {}

    def client(self):
        return XClient("fixture-local", httpx.MockTransport(self.handle))

    def handle(self, req):
        assert req.url.host == "api.x.com"
        path = req.url.path
        if path == "/2/users/me":
            op, payload = "me", {"id": self.user}
            assert req.method == "GET"
        elif path == "/2/media/upload/initialize":
            assert req.method == "POST" and self.uploads == []
            op, payload = "initialize", {"id": MEDIA}
            spec = json.loads(req.content)
            assert spec["media_category"] == "tweet_video" and spec["media_type"] == "video/mp4"
            self.total = spec["total_bytes"]
        elif path == f"/2/media/upload/{MEDIA}/append":
            assert req.method == "POST"
            mime = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + req.headers["content-type"].encode() + b"\r\n\r\n" + req.content)
            fields = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
                      for p in mime.iter_parts()}
            assert int(fields["segment_index"]) == len(self.uploads)
            self.uploads.append(fields["media"])
            op, payload = "append", {"expires_at": 2000000000}
        elif path == f"/2/media/upload/{MEDIA}/finalize":
            assert req.method == "POST" and sum(map(len, self.uploads)) == self.total
            op, payload = "finalize", {"id": MEDIA}
            if self.processing:
                payload["processing_info"] = self.processing
        elif path == "/2/media/upload":
            assert req.method == "GET" and dict(req.url.params) == {"media_id": MEDIA, "command": "STATUS"}
            op, payload = "status", {"id": MEDIA, "processing_info": self.status_info}
        else:
            assert (req.method, path) == ("POST", "/2/tweets")
            self.posts.append(json.loads(req.content))
            op, payload = "post", {"id": POST}
        self.calls.append(op)
        if op in self.after:
            self.after[op]()
        return httpx.Response(201 if op == "post" else 200, json={"data": payload})


@pytest.fixture(scope="module")
def baseline(tmp_path_factory, media):
    """Render and approve once. Each failure scenario receives its own SQLite backup and media."""
    settings = media_settings(Settings(data_dir=tmp_path_factory.mktemp("x_approved"),
                                       configs_dir=PROJECT_ROOT / "configs"))
    settings.ensure_dirs()
    upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    engine = make_engine(settings.db_url)
    try:
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, settings.configs_dir)
        with engine.connect() as conn:
            account = conn.execute(select(Account.id).where(Account.slug == "gaming")).scalar_one()
        source = harness((settings, engine, account), media["plain"])
        item = source.items[0]
        version, subject = rendered(source, item, framing="CENTER")
        approve(source, item, version["id"], subject["id"])
        return settings, account, source.source_id, (item, version, subject)
    finally:
        engine.dispose()


@pytest.fixture
def s2(tmp_path, baseline):
    original, account, source_id, _ = baseline
    settings = original.model_copy(update={"data_dir": tmp_path / "isolated"})
    settings.ensure_dirs()
    with closing(sqlite3.connect(original.db_path)) as origin, closing(sqlite3.connect(settings.db_path)) as dest:
        origin.backup(dest)
    shutil.copytree(original.media_dir, settings.media_dir, dirs_exist_ok=True)
    engine = make_engine(settings.db_url)
    try:
        yield SimpleNamespace(settings=settings, engine=engine, account=account, source_id=source_id,
                              paths=MediaPaths(settings.media_dir))
    finally:
        engine.dispose()


@pytest.fixture
def approved(baseline):
    return baseline[3]


@pytest.fixture
def manifest(s2, approved):
    item, version, subject = approved
    decision, = decisions_of(s2, item["id"])
    return {"account": s2.account, "item_id": item["id"], "edit_id": version["id"],
            "artifact_id": subject["id"], "decision_id": decision["id"], "rights_version": 1,
            "sha256": subject["sha256"], "user_id": USER, "text": TEXT}


@pytest.fixture
def run_args(s2, manifest):
    record = pilot.prepare(s2.engine, s2.paths, **manifest)
    return {"account": s2.account, "job_id": record["job_id"], "manifest_sha256": record["manifest_sha256"]}


def test_review_reserves_one_native_x_job_for_the_exact_master(s2, manifest):
    fields = ("artifact_id", "decision_id", "rights_version", "sha256", "user_id", "text")
    body = {key: manifest[key] for key in fields}
    body["edit_version_id"] = manifest["edit_id"]
    path = f"/api/accounts/gaming/content-items/{manifest['item_id']}/x-preparation"
    headers = {"X-Factory-Request": "1"}
    with TestClient(create_app(s2.settings)) as client:
        assert client.post(path, json=body).status_code == 403
        assert client.post(path.replace("/gaming/", "/food/"), headers=headers, json=body).status_code == 404
        changed = client.post(path, headers=headers, json={**body, "sha256": "0" * 64})
        assert changed.json()["detail"]["code"] == "X_BINDING_CHANGED"
        reply = client.post(path, headers=headers, json=body)
        assert reply.status_code == 200, reply.text
        row = reply.json()
        assert all(row[k] == v for k, v in body.items())
        assert client.post(path, headers=headers, json=body).json() == row
        alternate = client.post(path, headers=headers, json={**body, "text": "Changed"})
        assert alternate.json()["detail"]["code"] == "X_ATTEMPT_EXISTS"
    actual = pilot.status(s2.engine, account=s2.account, job_id=row["job_id"])
    assert actual["manifest_sha256"] == row["manifest_sha256"]
    assert actual["phase"] == "PREPARED" and actual["post_id"] is None


def test_review_can_request_only_the_bound_operator_window(s2, manifest, run_args, monkeypatch):
    from factory import x_operator
    launched = []
    monkeypatch.setattr(x_operator, "launch", lambda settings, slug, row: launched.append((slug, row["job_id"])))
    path = (f"/api/accounts/gaming/content-items/{manifest['item_id']}/x-preparation/"
            f"{run_args['job_id']}/operator-window")
    body = {"manifest_sha256":run_args["manifest_sha256"]}
    headers = {"X-Factory-Request":"1"}
    with TestClient(create_app(s2.settings)) as client:
        assert client.post(path, json=body).status_code == 403
        assert client.post(path.replace("/gaming/","/food/"), headers=headers, json=body).status_code == 404
        read = path.removesuffix("/operator-window")
        restored = client.get(read)
        assert restored.status_code == 200 and restored.headers["Cache-Control"] == "no-store"
        assert restored.json()["manifest_sha256"] == run_args["manifest_sha256"]
        assert restored.json()["text"] == manifest["text"] and restored.json()["user_id"] == manifest["user_id"]
        assert client.get(read.replace("/gaming/", "/food/")).status_code == 404
        assert client.get(read.replace(manifest["item_id"], "0"*26)).status_code == 404
        queue = client.get("/api/queue/jobs", params={"account":"gaming"}).json()["jobs"]
        listed = next(j for j in queue if j["id"] == run_args["job_id"])
        assert listed["result"] == {"prepared_item_id": manifest["item_id"]}
        assert restored.json()["run_id"] == listed["pipeline_id"]
        assert client.post(path, headers=headers, json={"manifest_sha256":"0"*64}).status_code == 409
        assert client.post(path, headers=headers, json={**body,"confirm":True}).status_code == 422
        assert not launched
        assert client.post(path, headers=headers, json=body).json() == {**body,"job_id":run_args["job_id"],"window_requested":True}
        assert launched == [("gaming", run_args["job_id"])]
    assert pilot.status(s2.engine,account=s2.account,job_id=run_args["job_id"])["phase"] == "PREPARED"


def test_original_master_posts_once_and_replay_survives_restart(s2, approved, manifest, run_args, monkeypatch):
    monkeypatch.setattr(pilot, "CHUNK_SIZE", 16 * 1024)
    provider = MockX()
    with provider.client() as client:
        done = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert (done["state"], done["phase"], done["post_id"]) == ("COMPLETED", "POST_CONFIRMED", POST)
    assert b"".join(provider.uploads) == file_of(s2, approved[2]).read_bytes()
    assert len(provider.uploads) >= 2 and all(len(chunk) == pilot.CHUNK_SIZE for chunk in provider.uploads[:-1])
    assert provider.posts == [{"text": TEXT, "media": {"media_ids": [MEDIA]}}]
    assert provider.calls[0] == "me" and provider.calls.count("initialize") == provider.calls.count("finalize") == 1
    assert provider.calls.index("initialize") < provider.calls.index("append") < provider.calls.index("finalize")
    assert provider.calls[-1] == "post"
    sent = provider.calls.copy()
    fresh = make_engine(s2.settings.db_url)
    try:
        again = pilot.prepare(fresh, s2.paths, **manifest)
        assert (again["job_id"], again["manifest_sha256"]) == (done["job_id"], done["manifest_sha256"])
        with provider.client() as client:
            replay = pilot.execute(fresh, s2.paths, **run_args, client=client)
        assert (replay["state"], replay["post_id"], provider.calls) == ("COMPLETED", POST, sent)
    finally:
        fresh.dispose()


def test_wrong_confirmation_and_cross_account_never_touch_wire(s2, manifest, run_args):
    with s2.engine.connect() as conn:
        other = conn.scalar(select(Account.id).where(Account.slug == "food"))
    assert other and other != s2.account
    with pytest.raises(ReviewError):
        pilot.prepare(s2.engine, s2.paths, **(manifest | {"text": "different confirmed text"}))
    with pytest.raises(ReviewError):
        pilot.prepare(s2.engine, s2.paths, **(manifest | {"account": other}))
    with pytest.raises(ReviewError):
        pilot.prepare(s2.engine, s2.paths, **(manifest | {"sha256": "0" * 64}))
    for field, wrong in (("decision_id", manifest["item_id"]), ("rights_version", 2)):
        with pytest.raises(ReviewError):
            pilot.prepare(s2.engine, s2.paths, **(manifest | {field: wrong}))
    provider = MockX()
    with provider.client() as client:
        for field, wrong in (("manifest_sha256", "f" * 64), ("account", other)):
            with pytest.raises(ReviewError):
                pilot.execute(s2.engine, s2.paths, **(run_args | {field: wrong}), client=client)
    assert not provider.calls


@pytest.mark.parametrize("change", ["rights", "master_bytes"])
def test_changed_rights_or_same_size_master_blocks_send(s2, approved, run_args, change):
    if change == "rights":
        set_rights(s2, "UNKNOWN", None, None)
    else:
        flip(file_of(s2, approved[2]))
    with pytest.raises(ReviewError):
        pilot.preflight(s2.engine, s2.paths, **run_args)
    provider = MockX()
    with provider.client() as client, pytest.raises(ReviewError):
        pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert provider.calls == []


def test_wrong_x_identity_never_creates_media_or_post(s2, run_args):
    provider = MockX()
    provider.user = "2355661"
    with provider.client() as client:
        refused = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert (refused["state"], refused["last_error"], provider.calls) == (
        "WAITING_RESOURCE", "X_ACCOUNT_MISMATCH", ["me"])
    provider.user = USER
    with provider.client() as client:
        done = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert done["post_id"] == POST and done["identities"] == 2 and len(provider.posts) == 1


def test_identity_limit_is_durable_even_when_every_login_is_wrong(s2, run_args):
    provider = MockX()
    provider.user = "2355661"
    with provider.client() as client:
        for _ in range(pilot.MAX_IDENTITIES):
            assert pilot.execute(s2.engine, s2.paths, **run_args, client=client)["post_id"] is None
        provider.user = USER
        exhausted = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert exhausted["identities"] == pilot.MAX_IDENTITIES and exhausted["post_id"] is None
    assert provider.calls == ["me"] * pilot.MAX_IDENTITIES


def expire_claimed_job(engine, job_id):
    with write_transaction(engine) as conn:
        affected = conn.execute(update(Job).where(Job.id == job_id, Job.lease_token.is_not(None)).values(
            lease_expires_at=utcnow() - timedelta(seconds=10))).rowcount
        assert affected == 1


@pytest.mark.parametrize("cut", ["initialize", "append", "finalize", "post"])
def test_crash_after_remote_effect_never_replays_ambiguous_write(s2, run_args, cut):
    provider = MockX()

    def worker_died():
        raise SystemExit("fixture worker exited before provider response was committed")

    provider.after[cut] = worker_died
    with provider.client() as client, pytest.raises(SystemExit):
        pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert provider.calls.count(cut) == 1
    expire_claimed_job(s2.engine, run_args["job_id"])
    fresh = make_engine(s2.settings.db_url)
    try:
        provider.after.clear()
        with provider.client() as client:
            result = pilot.execute(fresh, s2.paths, **run_args, client=client)
            assert result["state"] == "PUBLISH_STATUS_UNKNOWN" and result["post_id"] is None
            again = pilot.execute(fresh, s2.paths, **run_args, client=client)
        assert again["state"] == "PUBLISH_STATUS_UNKNOWN"
        assert provider.calls.count(cut) == 1 and len(provider.posts) == int(cut == "post")
    finally:
        fresh.dispose()


def test_cancel_before_any_transfer(s2, run_args):
    with pytest.raises(InvalidTransition):
        JobQueue(s2.engine).cancel(run_args["job_id"])
    with pytest.raises(ReviewError):
        pilot.cancel(s2.engine, account="wrong-account", job_id=run_args["job_id"])
    assert pilot.status(s2.engine, account=s2.account, job_id=run_args["job_id"])["state"] == "QUEUED"
    record = pilot.cancel(s2.engine, account=s2.account, job_id=run_args["job_id"])
    assert record["state"] == "CANCELLED"
    provider = MockX()
    with provider.client() as client:
        stopped = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert stopped["state"] == "CANCELLED" and provider.calls == []


def test_cancel_while_post_reply_is_lost_remains_unknown(s2, run_args):
    provider = MockX()

    def lose_after_cancellation():
        pilot.cancel(s2.engine, account=s2.account, job_id=run_args["job_id"])
        raise httpx.ReadTimeout("fixture connection lost after provider accepted the post")

    provider.after["post"] = lose_after_cancellation
    with provider.client() as client:
        unknown = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
        assert unknown["state"] == "PUBLISH_STATUS_UNKNOWN" and unknown["post_id"] is None
        again = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert again["state"] == "PUBLISH_STATUS_UNKNOWN" and len(provider.posts) == 1


def test_two_workers_cannot_dispatch_same_post(s2, run_args):
    provider = MockX()
    sending, release = Event(), Event()

    def hold_original():
        sending.set()
        assert release.wait(10), "concurrent operator did not finish in time"

    provider.after["post"] = hold_original
    with ThreadPoolExecutor(max_workers=1) as pool, provider.client() as first, provider.client() as second:
        worker = pool.submit(pilot.execute, s2.engine, s2.paths, **run_args, client=first)
        try:
            assert sending.wait(12), "first worker did not reach the post"
            try:
                competing = pilot.execute(s2.engine, s2.paths, **run_args, client=second)
            except ReviewError:
                pass
            else:
                assert competing["state"] not in {"COMPLETED", "CANCELLED"}
            assert provider.calls.count("post") == 1
        finally:
            release.set()
        assert worker.result(timeout=5)["post_id"] == POST
    assert len(provider.posts) == 1


def test_restart_from_confirmed_finalization_only_repeats_read(s2, run_args):
    provider = MockX()
    provider.processing = {"state": "pending", "check_after_secs": 0}

    def die_while_reading_status():
        raise SystemExit("fixture worker exited while waiting for a read")

    provider.after["status"] = die_while_reading_status
    with provider.client() as client, pytest.raises(SystemExit):
        pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert provider.calls.count("status") == 1 and provider.posts == []
    before = list(provider.uploads)
    expire_claimed_job(s2.engine, run_args["job_id"])
    restarted = make_engine(s2.settings.db_url)
    try:
        del provider.after["status"]
        with provider.client() as client:
            result = pilot.execute(restarted, s2.paths, **run_args, client=client)
        assert result["post_id"] == POST and result["state"] == "COMPLETED"
        assert provider.calls.count("status") == 2
        assert provider.calls.count("initialize") == provider.calls.count("finalize") == 1
        assert provider.uploads == before and len(provider.posts) == 1
    finally:
        restarted.dispose()


def test_restart_from_first_acknowledged_segment_uses_same_media_and_next_index(s2, approved, run_args, monkeypatch):
    provider = MockX()
    monkeypatch.setattr(pilot, "CHUNK_SIZE", 16 * 1024)
    original = pilot._Transfer.record

    def crash_after_first_commit(transfer, **changes):
        result = original(transfer, **changes)
        if changes.get("bytes_confirmed") == pilot.CHUNK_SIZE:
            raise SystemExit("fixture process died after first segment was committed")
        return result

    monkeypatch.setattr(pilot._Transfer, "record", crash_after_first_commit)
    with provider.client() as client, pytest.raises(SystemExit):
        pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert len(provider.uploads) == 1 and len(provider.uploads[0]) == pilot.CHUNK_SIZE
    expire_claimed_job(s2.engine, run_args["job_id"])
    monkeypatch.setattr(pilot._Transfer, "record", original)
    restarted = make_engine(s2.settings.db_url)
    try:
        queue = JobQueue(restarted)
        queue.reclaim_expired_x(run_args["job_id"])
        parked = pilot.status(restarted, account=s2.account, job_id=run_args["job_id"])
        assert (parked["state"], parked["bytes_confirmed"]) == ("RETRY_SCHEDULED", pilot.CHUNK_SIZE)
        assert queue.lease("fixture-general-pub", "PUB") is None
        assert queue.lease("fixture-general-pub", "PUB", job_id=run_args["job_id"]) is None
        assert queue.lease("fixture-other-account", "PUB", job_id=run_args["job_id"], x_account="wrong") is None
        with provider.client() as client:
            done = pilot.execute(restarted, s2.paths, **run_args, client=client)
        assert done["state"] == "COMPLETED" and done["post_id"] == POST
        assert provider.calls.count("initialize") == 1 and len(provider.uploads) >= 2
        assert b"".join(provider.uploads) == file_of(s2, approved[2]).read_bytes()
        assert len(provider.posts) == 1
    finally:
        restarted.dispose()


def test_rights_revoked_after_finalization_forbid_post(s2, run_args):
    provider = MockX()
    provider.after["finalize"] = lambda: set_rights(s2, "UNKNOWN", None, None)
    with provider.client() as client:
        blocked = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert blocked["state"] == "FAILED" and blocked["post_id"] is None
    assert provider.calls[-1] == "finalize" and not provider.posts


def test_status_timeout_only_resumes_the_read_and_keeps_poll_budget(s2, run_args):
    provider = MockX()
    provider.processing = {"state": "pending", "check_after_secs": 0}

    def unavailable():
        raise httpx.ReadTimeout("fixture status read timed out")

    provider.after["status"] = unavailable
    with provider.client() as client:
        parked = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert (parked["state"], parked["phase"], parked["polls"]) == ("WAITING_RESOURCE", "PROCESSING", 1)
    assert provider.calls[-1] == "status" and not provider.posts
    assert JobQueue(s2.engine).lease("fixture-general-pub-worker", "PUB") is None
    uploads = list(provider.uploads)
    del provider.after["status"]
    with provider.client() as client:
        done = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert (done["state"], done["post_id"], done["polls"]) == ("COMPLETED", POST, 2)
    assert provider.calls.count("initialize") == provider.calls.count("finalize") == len(provider.posts) == 1
    assert provider.uploads == uploads


def test_persistent_processing_exhausts_durable_poll_cap_without_posting(s2, run_args):
    provider = MockX()
    provider.processing = {"state": "pending", "check_after_secs": 0}
    provider.status_info = {"state": "in_progress", "check_after_secs": 0}
    with provider.client() as client:
        blocked = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
        assert (blocked["state"], blocked["polls"], blocked["last_error"]) == (
            "FAILED", pilot.MAX_POLLS, "X_CALL_LIMIT")
        assert pilot.execute(s2.engine, s2.paths, **run_args, client=client) == blocked
    assert provider.calls.count("status") == pilot.MAX_POLLS and not provider.posts


@pytest.mark.parametrize("event", ["cancel", "rights_revoked"])
def test_changes_during_consent_block_account_lookup(s2, run_args, event):
    provider = MockX()
    completed_consent = []

    def consent():
        if event == "cancel":
            assert pilot.cancel(s2.engine, account=s2.account, job_id=run_args["job_id"])["state"] == "CANCELLED"
        else:
            set_rights(s2, "UNKNOWN", None, None)
        completed_consent.append(event)

    with provider.client() as client:
        client.authorize = consent
        result = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert completed_consent == [event] and provider.calls == []
    assert result["state"] == ("CANCELLED" if event == "cancel" else "FAILED")


def test_late_receipt_after_operator_cancel_confirms_only_the_original_post(s2, run_args):
    provider = MockX()

    def cancel_after_dispatch():
        parked = pilot.cancel(s2.engine, account=s2.account, job_id=run_args["job_id"])
        assert (parked["state"], parked["inflight"], parked["post_id"]) == ("PUBLISH_STATUS_UNKNOWN", "POST", None)

    provider.after["post"] = cancel_after_dispatch
    with provider.client() as client:
        receipt = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
        replay = pilot.execute(s2.engine, s2.paths, **run_args, client=client)
    assert (receipt["state"], receipt["phase"], receipt["post_id"]) == ("COMPLETED", "POST_CONFIRMED", POST)
    assert replay == receipt and len(provider.posts) == 1
