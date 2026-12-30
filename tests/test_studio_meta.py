"""An external Studio request on a disposable account. No credentials or live traffic."""
import json
import multiprocessing
import os
import shutil
import time
from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.ai import budget, providers
from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.core.ids import utcnow
from factory.backend.creative import muse
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.migrate import upgrade
from factory.backend.database.models import AICall, Artifact, Job
from factory.backend.jobs.queue import JobQueue, cancel_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_meta as meta
from factory.backend.services import studio_muse
from factory.backend.services.config_service import seed_from_files
from factory.backend.settings import PROJECT_ROOT, Settings
from factory.backend.workers.runner import Worker
from factory.backend.workers.recovery import recover
from tests.loopback_client import TestClient
from test_creative_library import UI
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import ok
from test_studio_muse import ROOT, execute, prepare

TOKEN = "fixture-only-never-authorized"
OP = "video_external_example"
ACK = dict(id=OP, model="muse-video-2.0", object="video", type="video",
           status="queued", seconds="15", created_at=1700000000)
COST = 1_200_000


def settings_for(folder):
    return media_settings(Settings(data_dir=folder, configs_dir=PROJECT_ROOT / "configs",
                                   net_workers=1, meta_video_session=True))


def render(settings, db):
    with db.connect() as conn:
        render_id = conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render", Job.state == "QUEUED"))
    assert render_id
    execute(settings, db, render_id)


@pytest.fixture(scope="module")
def rehearsal(tmp_path_factory):
    # Reuse only a closed synthetic profile, never a user's files or a live database.
    settings = settings_for(tmp_path_factory.mktemp("studio") / "data")
    tools = tools_or_skip(settings)
    settings.ensure_dirs()
    upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    db = make_engine(settings.db_url)
    with make_session_factory(db).begin() as session:
        seed_from_files(session, settings.configs_dir)
    with TestClient(create_app(settings)) as api:
        url, body, job = prepare(api, "normal")
        execute(settings, db, job)
        render(settings, db)
        execute(settings, db, job)
        saved = ok(api.get(url))
        assert saved["phase"] == "READY" and not saved["external_offer"]["enabled"]
    db.dispose()
    generated = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=720x1280:r=24",
        "-f", "lavfi", "-i", "sine=frequency=250:sample_rate=48000", "-t", "15",
        "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-c:a", "aac",
        "-n", str(settings.data_dir / "external.mp4")])
    assert generated.ok, generated.stderr
    return settings.data_dir, url, body, saved


def start(api, db, settings, memory_keyring, url, body, saved):
    offer = saved["external_offer"]
    account = saved["account_id"]
    signed = dict(body, request_sha256=offer["request_sha256"])

    def submit(**changes):
        return api.post(url + "/meta", headers=UI, json=dict(signed, **changes))

    assert submit(confirmed=False).status_code == 422
    assert submit(request_sha256="a"*64).status_code == 409
    assert submit().status_code == 403
    permit = settings.data_dir / meta.PERMIT
    permit.write_text('{"account_id":1,"account_id":2}', encoding="utf-8")
    assert submit().status_code == 403
    grant = dict(account_id=account, request_sha256=offer["request_sha256"], project="demo",
                 credential_sha256=sha256(TOKEN.encode()).hexdigest(), rights="LICENSED",
                 rights_reference="synthetic-test", eligibility="OPERATOR_AND_END_USERS_ELIGIBLE",
                 approval="ONE_PERSONAL_TEXT_VIDEO", max_micros=COST, currency="USD",
                 expires_at=(utcnow()+timedelta(hours=1)).isoformat())
    permit.write_text(json.dumps(grant), encoding="utf-8")
    assert submit().status_code == 403  # paid AI off
    budget.set_paid_ai(db, enabled=True, daily_cap_micros=COST, monthly_cap_micros=COST,
                       time_zone=meta.BUDGET_TIME_ZONE, actor="ui")
    assert submit().status_code == 403  # no credential
    memory_keyring.set_password(providers.KEYRING_SERVICE,
                                providers.keyring_username(f"meta-muse-{account}-demo"), TOKEN)
    assert ok(api.get(url))["external_offer"]["enabled"]
    assert api.post(url.replace("gaming", "food")+"/meta", headers=UI, json=signed).status_code == 404
    assert not ok(api.get(url.replace("gaming", "food").rsplit("/", 1)[0]))["plans"]
    receipt = ok(submit())
    assert ok(submit()) == receipt
    return receipt, signed


def run_once(folder, job, scenario):
    # A fresh OS process per NET lease. Record requests at the simulated provider boundary.
    settings = settings_for(folder)
    db = make_engine(settings.db_url)
    original = muse.MetaVideo

    class InterruptedDownload(httpx.SyncByteStream):
        def __iter__(self):
            yield (folder / "external.mp4").read_bytes()[:8192]
            raise httpx.ReadError("synthetic disconnect")

    def send(request):
        assert request.headers["authorization"] == "Bearer " + TOKEN
        with (folder / "wire.log").open("a", encoding="ascii") as output:
            output.write(f"{request.method} {request.url.path}\n")
        if request.method == "POST":
            if scenario == "crash":
                # This disposable spawned worker is gone after sending, before saving any reply.
                assert multiprocessing.parent_process() is not None
                os._exit(73)
            if scenario == "late":
                with write_transaction(db) as conn:
                    assert cancel_in(conn, job)
            if scenario == "stale":
                with db.connect() as conn:
                    owner = conn.scalar(select(Job.lease_owner).where(Job.id == job))
                assert JobQueue(db).release_owned_by(owner, reason="test handover") == [job]
                Worker(settings, db, ResourceClass.NET, max_jobs=1, idle_exit_s=0).run(job_id=job)
                with db.connect() as conn:
                    assert conn.scalar(select(AICall.error_class).where(AICall.job_id == job)) == "INTERRUPTED"
            if scenario == "lost":
                raise httpx.ReadError("acknowledgement lost")
            return httpx.Response(200, json=ACK)
        if request.url.path.endswith("/content"):
            if scenario == "partial":
                return httpx.Response(200, stream=InterruptedDownload(), headers={"content-type": "video/mp4"})
            raw = b"invalid" if scenario == "invalid" else (folder / "external.mp4").read_bytes()
            return httpx.Response(200, content=raw, headers={"content-type": "video/mp4"})
        if scenario == "read_timeout":
            raise httpx.ReadTimeout("synthetic timeout")
        if scenario == "pending":
            return httpx.Response(200, json=ACK)
        if scenario == "completed_without_size":
            # VideoResource.size is optional even after the job finishes.
            return httpx.Response(200, json=dict(ACK, status="completed", completed_at=1700000100))
        return httpx.Response(200, json=dict(ACK, status="completed", size="720x1280",
                                             prompt="sample", completed_at=1700000100))

    def local(*args, **kwargs):
        if scenario == "cut":
            # Narrow the cap after the reservation but before the guard at the HTTP boundary.
            budget.set_paid_ai(db, enabled=True, daily_cap_micros=0, monthly_cap_micros=COST,
                               time_zone=meta.BUDGET_TIME_ZONE, actor="ui")
        return original(*args, transport=httpx.MockTransport(send), **kwargs)

    with patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network")), \
            patch.object(meta, "_claim_root", return_value=folder.parent / "claims"), \
            patch("keyring.get_password", return_value=TOKEN), patch.object(muse, "MetaVideo", local):
        with write_transaction(db) as conn:
            conn.execute(update(Job).where(Job.id == job).values(next_attempt_at=utcnow()-timedelta(seconds=5)))
        Worker(settings, db, ResourceClass.NET, max_jobs=1, idle_exit_s=0).run(job_id=job)
        with db.connect() as conn:
            print(conn.execute(select(Job.state, Job.last_error).where(Job.id == job)).one())
    db.dispose()


def restart(settings, job, scenario):
    child = multiprocessing.get_context("spawn").Process(target=run_once, args=(settings.data_dir, job, scenario))
    child.start()
    child.join(100)
    assert child.exitcode == (73 if scenario == "crash" else 0)
    child.close()


@pytest.mark.parametrize("scenario", ["lost", "invalid", "late", "cut", "crash", "stale", "pending", "partial"])
def test_account_bound_recovery(rehearsal, tmp_path, memory_keyring, scenario):
    root, url, body, saved = rehearsal
    settings = settings_for(tmp_path / "data")
    shutil.copytree(root, settings.data_dir)
    db = make_engine(settings.db_url)
    with TestClient(create_app(settings)) as api:
        receipt, signed = start(api, db, settings, memory_keyring, url, body, saved)
        job = receipt["job_id"]
        doc = ROOT + "/" + receipt["id"]
        assert ok(api.get(doc))["mode"] == "META"
        assert api.get(doc.replace("gaming", "food")).status_code == 404
        assert api.post(doc + "/run", headers=UI, json=body).status_code == 409
        offline = settings.model_copy(update={"meta_video_session": False})
        Worker(offline, db, ResourceClass.NET, max_jobs=1, idle_exit_s=0).run(job_id=job)
        assert ok(api.get(doc))["state"] == "QUEUED"
    db.dispose()
    if scenario == "lost":
        restored = tmp_path / "restored"
        shutil.copytree(settings.data_dir, restored)
    restart(settings, job, scenario)
    if scenario == "crash":
        assert recover(settings, db, remove_tmp=True).reclaimed_jobs == [job]
        restart(settings, job, "completed")
    with TestClient(create_app(settings)) as api:
        first = ok(api.get(doc))
        assert first["job_id"] == job and not first["master"] and not first["review"], first
        assert first["counts"]["create"] == (0 if scenario == "cut" else 1), first
        if scenario in ("lost", "cut", "crash"):
            assert first["phase"] == "OUTCOME_UNKNOWN" and not first["operation_id"], first
        elif scenario == "late":
            assert first["state"] == "CANCELLED" and first["operation_id"] == OP, first
        elif scenario in ("invalid", "stale"):
            assert first["phase"] == "CHECK_REQUIRED" and first["operation_id"] == OP, first
            assert first["blocking_reason"] == "DELIVERY_UNVERIFIED"
        else:
            assert first["phase"] == "POLLING" and first["operation_id"] == OP, first
            if scenario == "partial":
                assert first["poll_wait"]["reason"] == "READ_FAILED" and first["poll_wait"]["content"]
                assert first["counts"] == {"create": 1, "status": 1, "content": 1}
                assert not first["source_sha256"]
                with db.connect() as conn:
                    call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
                    assert call.state == "SUBMITTING" and not call.success and call.output_sha256 is None
                    assert call.estimated_cost_micros == COST and call.actual_cost_micros is None
        assert ok(api.post(url+"/meta", headers=UI, json=signed)) == receipt
        assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    if scenario == "lost":
        restart(settings_for(restored), job, "completed")
        assert not (restored / "wire.log").exists()
        with TestClient(create_app(settings_for(restored))) as cloned:
            snapshot = ok(cloned.get(doc))
            assert snapshot["state"] == "FAILED" and snapshot["counts"]["create"] == 0, snapshot
    recovered = scenario in ("pending", "partial")
    if recovered:
        time.sleep(15)
        restart(settings, job, "completed_without_size")
        render(settings, db)
        restart(settings, job, "completed")
    with TestClient(create_app(settings)) as api:
        last = ok(api.get(doc))
        assert ok(api.post(url+"/meta", headers=UI, json=signed)) == receipt
        assert ok(api.get(url))["master"] == saved["master"]
        if recovered:
            assert last["phase"] == "READY" and last["state"] == "COMPLETED", last
            assert last["operation_id"] == OP and last["master"] != saved["master"]
            item = last["review"]["item_id"]
            master = f"/api/accounts/gaming/content-items/{item}/approval-renders/{last['master']['id']}"
            download = api.get(master)
            assert download.status_code == 200 and sha256(download.content).hexdigest() == last["master"]["sha256"]
            assert api.get(master.replace("gaming", "food")).status_code == 404
            print("External synthetic Review", job, item, last["master"])
        else:
            assert last == first and last["state"] == ("CANCELLED" if scenario == "late" else "FAILED")
    counts = {"lost": (1, 0, 0), "invalid": (1, 1, 1), "pending": (1, 2, 1), "partial": (1, 2, 2),
              "cut": (0, 0, 0), "late": (1, 0, 0), "crash": (1, 0, 0), "stale": (1, 0, 0)}[scenario]
    assert last["counts"] == dict(zip(("create", "status", "content"), counts))
    log = settings.data_dir / "wire.log"
    wire = log.read_text(encoding="ascii").splitlines() if log.exists() else []
    status = f"GET /v1/videos/{OP}"
    assert wire == (["POST /v1/videos"]*counts[0] + [status]*(counts[1] - counts[2]) +
                    [status, status + "/content"]*counts[2])
    with db.connect() as conn:
        call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
        assert call.estimated_cost_micros == COST and call.actual_cost_micros is None
        assert call.state == ("SUCCESS" if recovered else "OUTCOME_UNKNOWN")
        if scenario in ("crash", "late", "stale"):
            assert call.error_class == "INTERRUPTED" and call.finished_at
        policy = budget.get_policy(conn, meta.BUDGET_TIME_ZONE)
        assert budget.usage(conn, policy, call.created_at)["today"]["amount_micros"] == COST
        source = conn.execute(select(Artifact.__table__).where(Artifact.id == job)).one_or_none()
        if recovered:
            assert source.rights_class == "LICENSED" and source.rights_evidence_note == "synthetic-test"
            assert source.sha256 == sha256((settings.data_dir / "external.mp4").read_bytes()).hexdigest()
        else:
            assert source is None
        print("Simulated counts and hold", scenario, counts, call.estimated_cost_micros, call.actual_cost_micros)
    db.dispose()


def test_meta_read_timeout_preserves_original_window_and_reservation(rehearsal, tmp_path, memory_keyring, monkeypatch):
    root, url, body, saved = rehearsal
    settings = settings_for(tmp_path / "data")
    shutil.copytree(root, settings.data_dir)
    db = make_engine(settings.db_url)
    start_at = now = utcnow()
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    with TestClient(create_app(settings)) as api:
        receipt, signed = start(api, db, settings, memory_keyring, url, body, saved)
        job = receipt["job_id"]
        doc = ROOT + "/" + receipt["id"]
        for offset, expected in ((0, 1), (1, 1), (muse.POLL_SECONDS, 2)):
            now = start_at + timedelta(seconds=offset)
            run_once(settings.data_dir, job, "read_timeout")
            view = ok(api.get(doc))
            assert view["phase"] == "POLLING" and view["operation_id"] == OP
            assert view["counts"] == dict(create=1, status=expected, content=0)
            wait = view["poll_wait"]
            assert wait["reason"] == "READ_FAILED" and not wait["content"]
            assert wait["deadline_at"] == (start_at + timedelta(seconds=studio_muse.POLL_WINDOW_S)).isoformat()
        now = start_at + timedelta(seconds=studio_muse.POLL_WINDOW_S)
        run_once(settings.data_dir, job, "completed")
        final = ok(api.get(doc))
        assert final["state"] == "FAILED" and final["phase"] == "CHECK_REQUIRED"
        assert final["blocking_reason"] == "DELIVERY_UNVERIFIED" and not final["master"] and not final["review"]
        assert final["operation_id"] == OP and final["counts"] == dict(create=1, status=2, content=0)
        assert ok(api.post(url+"/meta", headers=UI, json=signed)) == receipt
        assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
        with db.connect() as conn:
            call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
            assert call.state == "OUTCOME_UNKNOWN" and call.error_class == "TIMEOUT"
            assert call.estimated_cost_micros == COST and call.actual_cost_micros is None
            policy = budget.get_policy(conn, meta.BUDGET_TIME_ZONE)
            assert budget.usage(conn, policy, call.created_at)["today"]["amount_micros"] == COST
    db.dispose()
