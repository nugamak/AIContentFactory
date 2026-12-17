"""A discovered link alone never grants access to the picture."""
import hashlib
import json
import threading
from contextlib import contextmanager
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import update

from factory.backend.core import ffmpeg
from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.discovery import acquisition, service
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.pipeline import ingest
from factory.backend.workers.context import JobContext
from tests.activation_helpers import activation_settings
from tests.test_discovery import disc, make_profile, rows, run_now


@contextmanager
def mirror(media):
    calls = []

    class Server(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            result = media.get(self.path, 404)
            if isinstance(result, int):
                self.send_error(result)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Server) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls
        finally:
            server.shutdown()
            thread.join(5)


def rule(data, key):
    return {"external_id": key, "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data), "max_seconds": 30, "rights_class": "OWN", "basis": "Synthetic test",
            "evidence": "Owned test asset", "use": "CLIP_ONLY",
            "expires_at": (utcnow() + timedelta(days=1)).isoformat()}


def configure(settings, account, profile, origin, items):
    path = settings.data_dir / "permitted-originals" / account.id / (profile["id"] + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": 1, "profile_version": profile["version"], "profile_id": profile["id"],
            "account_id": account.id, "origin": origin, "originals": items}
    path.write_text(json.dumps(data))
    return path


def take(engine, settings, job):
    queue = JobQueue(engine)
    lease = queue.lease("W" * 26, "NET", job_id=job["id"])
    assert lease
    queue.start(lease)
    return JobContext(lease, settings, engine, "W" * 26, identity=None)


@pytest.fixture
def found(disc):
    settings, engine, account, other = disc
    profile = make_profile(settings, engine, account)
    run_id, _ = run_now(settings, engine, account, profile["id"])
    detail = service.run_detail(engine, settings, account, run_id)
    keys = [x["source"]["external_id"] for x in detail["results"]["kept"]]
    assert len(keys) >= 2
    assert not rows(engine, Job, Job.stage == acquisition.STAGE)
    return settings, engine, account, profile, keys


@pytest.mark.parametrize("auto", [False, True])
def test_original_scheduled_repeat_and_crash_after_ingest(found, tmp_path, monkeypatch, auto):
    s, engine, account, profile, keys = found
    s = activation_settings(s, tmp_path / "active").model_copy(update={"disk_critical_gb": 0.0})
    tools = ffmpeg.locate(s.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        pytest.skip("needs FFmpeg")
    sample = tmp_path / "sample.mp4"
    assert ffmpeg.run(tools.ffmpeg, ["-v", "error", "-f", "lavfi", "-i", "color=blue:s=96x96:d=1",
                                      "-c:v", "libx264", str(sample)]).ok
    raw = sample.read_bytes()
    item = rule(raw, keys[0])
    if auto:
        item['review_clip'] = dict(version=1, min_seconds=10, max_seconds=20, topic_words=['test'])
    path = "/" + item["sha256"] + ".mp4"
    with mirror({path: raw}) as (origin, calls):
        configure(s, account, profile, origin, [item])
        run, _ = run_now(s, engine, account, profile["id"])
        [job] = rows(engine, Job, Job.stage == acquisition.STAGE)
        assert job["account_id"] == account.id and job["payload"]["run_id"] == run
        ctx = take(engine, s, job)
        monkeypatch.setattr(ctx, "report_progress", lambda **kw: None)
        run_now(s, engine, account, profile["id"])
        assert len(rows(engine, Job, Job.stage == acquisition.STAGE)) == 1
        first = acquisition.acquire(ctx)
        # Reclaim the attempt after the ingest transaction, before queue completion.
        queue = JobQueue(engine)
        from dataclasses import replace
        with write_transaction(engine) as conn:
            conn.execute(update(Job).where(Job.id == job["id"]).values(lease_token="R" * 26))
        newer = replace(ctx.lease, token="R" * 26)
        assert acquisition.acquire(JobContext(newer, s, engine, "W" * 26, identity=None)) == first
        queue.complete(newer, first)
        assert calls == [path]
    [pipeline] = rows(engine, PipelineRun)
    [source] = rows(engine, Artifact)
    assert source["sha256"] == item["sha256"] and source["rights_class"] == "OWN"
    assert source["producer"]["discovery_run_id"] == run
    assert pipeline["id"] == first["pipeline_id"] and not pipeline["paid_ai_opt_in"]
    assert pipeline["created_by"] == "policy:permitted-original"
    assert len(rows(engine, Job, Job.pipeline_id == first["pipeline_id"])) == 1
    detail = service.run_detail(engine, s, account, run)
    transfer, = [v["original"] for v in detail["results"]["kept"] if "original" in v]
    assert transfer["pipeline_id"] == first["pipeline_id"]
    assert transfer.get("production") == ({"state": "PROCESSING", "clip_id": None, "job_id": None} if auto else None)
    if auto:
        from factory.backend.discovery import production
        with write_transaction(engine) as conn:
            production.schedule(conn, pipeline, utcnow())
            production.schedule(conn, pipeline, utcnow())
        [preparation] = rows(engine, Job, Job.stage == production.STAGE)
        assert preparation["payload"]["artifact_id"] == source["id"]
        assert preparation["account_id"] == account.id
        assert preparation["pipeline_id"] == pipeline["id"]
        assert queue.cancel(preparation["id"])
        detail = service.run_detail(engine, s, account, run)
        linked, = [v["original"] for v in detail["results"]["kept"] if "original" in v]
        assert linked["production"] == {"state": "BLOCKED", "job_id": preparation["id"], "clip_id": None}


@pytest.fixture
def staging_space():
    # Exercise the real reservation policy without depending on the runner's free space.
    usage = SimpleNamespace(free=100 * ingest.GIB)
    with patch.object(ingest, "shutil", wraps=ingest.shutil) as local:
        local.disk_usage.return_value = usage
        yield usage


def test_critical_disk_blocks_original_before_fetch(found, staging_space):
    s, engine, account, profile, keys = found
    staging_space.free = int(s.disk_critical_gb * ingest.GIB) - 1
    with mirror({}) as (origin, calls):
        configure(s, account, profile, origin, [rule(b"alpha", keys[0])])
        run_now(s, engine, account, profile["id"])
        [job] = rows(engine, Job, Job.stage == acquisition.STAGE)
        with pytest.raises(PermanentJobError, match="DISK_CRITICAL"):
            acquisition.acquire(take(engine, s, job))
        assert not calls
    assert not rows(engine, PipelineRun)
    assert not rows(engine, Artifact)


def test_unavailable_revoked_and_corrupt_are_independent(found, monkeypatch, staging_space):
    s, engine, account, profile, keys = found
    items = [rule(b"alpha", keys[0]), rule(b"bravo", keys[1])]
    routes = {"/" + i["sha256"] + ".mp4": value for i, value in zip(items, [503, b"wrong"])}
    with mirror(routes) as (origin, calls):
        path = configure(s, account, profile, origin, items)
        run_now(s, engine, account, profile["id"])
        jobs = {j["payload"]["external_id"]: j for j in rows(engine, Job, Job.stage == acquisition.STAGE)}
        ctx = take(engine, s, jobs[keys[0]])
        with pytest.raises(TransientJobError, match="TEMPORARILY"):
            acquisition.acquire(ctx)
        second = take(engine, s, jobs[keys[1]])
        monkeypatch.setattr(second, "report_progress", lambda **kw: None)
        with pytest.raises(PermanentJobError, match="DIGEST"):
            acquisition.acquire(second)
        path.rename(path.with_suffix(".removed"))
        with pytest.raises(PermanentJobError, match="PERMISSION"):
            acquisition.acquire(ctx)
        assert len(calls) == 2
    assert not rows(engine, PipelineRun)
    assert not rows(engine, Artifact)


def test_bad_entry_does_not_disable_an_independent_original(found):
    s, engine, account, profile, keys = found
    a, b = rule(b"a", keys[0]), rule(b"b", keys[1])
    configure(s, account, profile, "http://127.0.0.1:8800", [a, {**a, "use": "UNKNOWN"}, b, {}])
    run_now(s, engine, account, profile["id"])
    [job] = rows(engine, Job, Job.stage == acquisition.STAGE)
    assert job["payload"]["external_id"] == keys[1]
    ctx = take(engine, s, job)
    with write_transaction(engine) as conn:
        conn.execute(update(Job).where(Job.id == job["id"]).values(lease_expires_at=utcnow() - timedelta(seconds=1)))
    with pytest.raises(acquisition.JobCancelled, match="expired"):
        acquisition.acquire(ctx)
    assert not rows(engine, PipelineRun)


def test_fixture_scope_expiry_and_foreign_owner(found):
    s, engine, account, profile, keys = found
    item = rule(b"owned", keys[0])
    for origin in ["https://example.org", "http://127.0.0.1:8080/a", "http://name@127.0.0.1:8080",
                   "http://127.0.0.1:22", "http://127.0.0.1:8080?url=foo"]:
        configure(s, account, profile, origin, [item])
        assert acquisition._mirror(s, account.id, profile["id"], profile["version"]) is None
    local = "http://127.0.0.1:8080"
    path = configure(s, account, profile, local, [item])
    manifest = json.loads(path.read_bytes())
    for bad in [{"account_id": "foreign"}, {"profile_id": "foreign"}, {"profile_version": 2}]:
        path.write_text(json.dumps({**manifest, **bad}))
        assert acquisition._mirror(s, account.id, profile["id"], profile["version"]) is None
    configure(s, account, profile, local, [{**item, "expires_at": (utcnow() - timedelta(days=1)).isoformat()}])
    run_now(s, engine, account, profile["id"])
    assert not rows(engine, Job, Job.stage == acquisition.STAGE)


def test_revocation_after_transfer_before_activation(found, tmp_path, monkeypatch):
    s, engine, account, profile, keys = found
    s = activation_settings(s, tmp_path / "active").model_copy(update={"disk_critical_gb": 0.0})
    blob = b"this probe changes the operator grant"
    item = rule(blob, keys[0])
    route = "/" + item["sha256"] + ".mp4"
    with mirror({route: blob}) as (origin, calls):
        path = configure(s, account, profile, origin, [item])
        run_now(s, engine, account, profile["id"])
        [job] = rows(engine, Job, Job.stage == acquisition.STAGE)
        ctx = take(engine, s, job)
        monkeypatch.setattr(ctx, "report_progress", lambda **kw: None)
        monkeypatch.setattr(acquisition, "_probe", lambda *args: path.rename(path.with_suffix(".removed")))
        with pytest.raises(PermanentJobError, match="PERMISSION"):
            acquisition.acquire(ctx)
        assert calls == [route]
    assert not rows(engine, PipelineRun)
    assert not rows(engine, Artifact)


def test_desktop_permission_after_scan_and_replay(found, monkeypatch):
    from dataclasses import replace
    from factory.backend.discovery import original_grant as grants

    s, engine, account, profile, keys = found
    match = next(m for m in grants.choices(engine, s) if m.external_id == keys[0])
    origin = "http://127.0.0.1:5349"
    item = acquisition.Permission(**rule(b"owned", match.external_id),
                                  review_clip=dict(version=1, min_seconds=10, max_seconds=20, topic_words=["test"]))
    path = s.data_dir / "permitted-originals" / account.id / (profile["id"] + ".json")
    for bad in [replace(match, account="A" * 26), replace(match, revision=2), replace(match, external_id=keys[1])]:
        with pytest.raises(ValueError):
            grants.register(engine, s, bad, origin, item)
    with pytest.raises(ValueError):
        grants.register(engine, s, match, "https://youtube.com", item)
    assert not path.exists()
    with monkeypatch.context() as patch:
        def interrupted(*args, **kwargs):
            raise OSError()
        patch.setattr(acquisition, "schedule", interrupted)
        with pytest.raises(OSError):
            grants.register(engine, s, match, origin, item)
    assert path.exists() and not rows(engine, Job, Job.stage == acquisition.STAGE)
    saved = path.read_bytes()
    job = grants.register(engine, s, match, origin, item)
    assert job.created
    assert not grants.register(engine, s, match, origin, item).created
    with pytest.raises(ValueError):
        grants.register(engine, s, match, origin, item.model_copy(update={"size": 6}))
    assert saved == path.read_bytes()
    result = service.run_detail(engine, s, account, match.run)
    kept = next(x for x in result["results"]["kept"] if x["source"]["external_id"] == match.external_id)
    assert kept["original"]["job_id"] == job.job_id
    take(engine, s, rows(engine, Job, Job.stage == acquisition.STAGE)[0])
    run_now(s, engine, account, profile["id"])
    assert len(rows(engine, Job, Job.stage == acquisition.STAGE)) == 1


def test_local_original_blocks_pending_mirror_before_any_get(found, tmp_path):
    from tests.loopback_client import TestClient
    from test_pipeline_ingest import finalize, staged_upload
    from factory.backend.api.app import create_app

    s, engine, account, profile, keys = found
    s = activation_settings(s, tmp_path / "active").model_copy(update={"disk_critical_gb": 0.0})
    item = rule(b"separate encode" * 1024, keys[0])
    with mirror({}) as (origin, calls):
        configure(s, account, profile, origin, [item])
        run_now(s, engine, account, profile["id"])
        job, = rows(engine, Job, Job.stage == acquisition.STAGE)
        with TestClient(create_app(s, ui_dir=tmp_path / "no-ui")) as api:
            response = finalize(api, staged_upload(api), youtube_url="https://youtu.be/" + keys[0])
            assert response.status_code == 201, response.text
        assert acquisition.acquire(take(engine, s, job))["duplicate"]
        assert not calls and len(rows(engine, PipelineRun)) == 1
