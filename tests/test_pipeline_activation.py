"""F1: real SQLite atomicity and local bytes; synthetic media/models, no ASR inference."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import SQLAlchemyError

from factory.backend.asr.config import asr_config, load_asr_config
from factory.backend.asr.frozen import FrozenAsrInvalid, for_run
from factory.backend.asr.models import model_dir
from factory.backend.core.ids import hash_payload
from factory.backend.database.base import make_engine, write_transaction
from factory.backend.database.models import Artifact, AuditLog, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import activation, ingest, prepare, rank, select as selection, transcribe, transition
from factory.backend.pipeline.storage import read_manifest
from tests import test_pipeline_ingest as api
from tests import test_pipeline_prepare as media_helpers


@pytest.fixture
def app_settings(migrated, tmp_path):
    return api.app_settings.__wrapped__(migrated, tmp_path)


@pytest.fixture
def engine(app_settings):
    yield from api.engine.__wrapped__(app_settings)


@pytest.fixture
def client(app_settings, tmp_path):
    yield from api.client.__wrapped__(app_settings, tmp_path)


@pytest.fixture(scope="module")
def generated_media(tmp_path_factory):
    return media_helpers.media.__wrapped__(tmp_path_factory)


def setup_branch(client, existing):
    if existing:
        initial = api.finalize(client, api.staged_upload(client))
        assert initial.status_code == 201, initial.text
    upload = api.staged_upload(client)
    rights = {"confirm_current": True, "expected_rights_version": 1} if existing else api.OWN
    return upload, rights


def state(engine):
    return {model.__tablename__: api.rows(engine, model) for model in (Artifact, PipelineRun, Job, AuditLog)}


def assert_job(engine, run_id):
    [run] = api.rows(engine, PipelineRun, PipelineRun.id == run_id)
    [job] = api.rows(engine, Job, Job.pipeline_id == run_id)
    assert run["current_job_id"] == job["id"]
    assert job["stage"] == "s1.prepare" and job["resource_class"] == "CPU" and job["state"] == "QUEUED"
    assert job["account_id"] == run["account_id"]
    assert job["payload"] == {"run_id": run_id, "account_id": run["account_id"], "generation": 0}
    assert job["idempotency_key"] == f"s1:prepare:{run_id}:g0"
    assert not run["paid_ai_opt_in"]
    return run


@pytest.mark.parametrize("existing", [False, True])
def test_both_branches_freeze_and_replay_without_current_configuration(client, engine, app_settings, existing):
    upload, rights = setup_branch(client, existing)
    before = state(engine)
    result = api.finalize(client, upload, rights)
    assert result.status_code == 201, result.text
    run = assert_job(engine, result.json()["id"])
    frozen = run["config_snapshot"]
    config = load_asr_config(app_settings.configs_dir / "asr.toml")
    assert for_run(frozen, app_settings.configs_dir) == config
    assert frozen["asr"]["requested"] == {k: v for k, v in frozen["asr"].items() if k not in ("requested", "history")}
    assert frozen["asr"]["history"] == [] and frozen["language"] is None
    assert frozen["config_provenance"]["scope"] == "GLOBAL_ACCOUNT"
    assert frozen["caption_preset_ref"] == hash_payload(frozen["caption_preferences"]["payload"])
    assert rank.frozen_items(frozen)
    assert len(api.rows(engine, Job)) == len(before["jobs"]) + 1
    (app_settings.configs_dir / "asr.toml").unlink()
    (app_settings.configs_dir / "selection.toml").unlink()
    after = state(engine)
    replay = api.finalize(client, upload, rights)
    assert replay.status_code == 200 and replay.json()["id"] == run["id"]
    assert state(engine) == after


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("failure", ["job_insert", "after_enqueue", "audit_insert"])
def test_atomic_rollback_and_retry(client, engine, app_settings, monkeypatch, existing, failure):
    upload, rights = setup_branch(client, existing)
    before = state(engine)
    real = ingest.enqueue_in
    if failure == "after_enqueue":
        def fail(conn, spec, **kw):
            real(conn, spec, **kw)
            raise SQLAlchemyError("injected after actual job insert")
        monkeypatch.setattr(ingest, "enqueue_in", fail)
    else:
        table = "jobs" if failure == "job_insert" else "audit_log"
        if failure == "audit_insert":
            table = AuditLog.__tablename__
        with engine.begin() as conn:
            conn.execute(text(f"CREATE TRIGGER f1_injected BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT, 'injected'); END"))
    response = api.finalize(client, upload, rights)
    assert response.status_code == 503 and response.json()["detail"]["code"] == "ACTIVATION_UNAVAILABLE"
    assert state(engine) == before
    monkeypatch.setattr(ingest, "enqueue_in", real)
    if failure != "after_enqueue":
        with engine.begin() as conn:
            conn.execute(text("DROP TRIGGER f1_injected"))
    response = api.finalize(client, upload, rights)
    assert response.status_code == 201, response.text
    assert_job(engine, response.json()["id"])
    assert len(api.rows(engine, Job)) == len(before["jobs"]) + 1
    assert api.finalize(client, upload, rights).status_code == 200


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("damage,code", [("missing", "MODEL_NOT_PREPARED"), ("bytes", "MODEL_INVALID"),
                                         ("revision", "MODEL_INVALID"), ("pin", "MODEL_NOT_PINNED")])
def test_unready_model_rejected_before_writes(client, engine, app_settings, existing, damage, code):
    upload, rights = setup_branch(client, existing)
    before = state(engine)
    path = app_settings.configs_dir / "asr.toml"
    config = load_asr_config(path)
    directory = model_dir(app_settings.asr_models_dir, "small", config.models["small"])
    if damage == "missing":
        (directory / "manifest.json").unlink()
    elif damage == "bytes":
        binary = directory / "model.bin"
        stat = binary.stat()
        binary.write_bytes(b"!" * stat.st_size)
        os.utime(binary, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    elif damage == "revision":
        manifest = directory / "manifest.json"
        obj = json.loads(manifest.read_text("utf-8")); obj["revision"] = "0" * 40
        manifest.write_text(json.dumps(obj), encoding="utf-8")
    else:
        old = config.models["small"].files["model.bin"].sha256
        path.write_text(path.read_text("utf-8").replace(f'sha256 = "{old}"', ""), encoding="utf-8")
    response = api.finalize(client, upload, rights)
    assert response.status_code == 503 and response.json()["detail"]["code"] == code, response.text
    assert state(engine) == before
    acc = api.account_id(engine, "gaming")
    assert api.paths(app_settings).staged(acc, upload).read_bytes() == api.DATA


def test_wrong_account_precedes_model_preflight(client, engine, app_settings, monkeypatch):
    upload = api.staged_upload(client)
    def forbidden(*args, **kwargs):
        pytest.fail("wrong account reached ASR preflight")
    monkeypatch.setattr(ingest, "snapshot_for_new_run", forbidden)
    response = api.finalize(client, upload, slug="food")
    assert response.status_code == 404
    assert api.rows(engine, Job) == [] and api.rows(engine, PipelineRun) == []


def test_legacy_replay_does_not_activate_or_mutate(client, engine):
    upload = api.staged_upload(client)
    run_id = api.finalize(client, upload).json()["id"]
    with write_transaction(engine) as conn:
        conn.execute(update(PipelineRun).where(PipelineRun.id == run_id).values(
            config_snapshot={"schema": 1, "language": None}, current_job_id=None))
        conn.execute(Job.__table__.delete().where(Job.pipeline_id == run_id))
    before = state(engine)
    response = api.finalize(client, upload)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "LEGACY_RUN_NOT_ACTIVATED"
    assert state(engine) == before


@pytest.mark.parametrize("same_key", [False, True])
def test_concurrent_existing_confirmation_one_cas_one_job(client, engine, app_settings, same_key):
    initial = api.finalize(client, api.staged_upload(client)).json()
    uploads = [api.staged_upload(client), api.staged_upload(client)]
    if same_key:
        uploads[1] = uploads[0]
    barrier = threading.Barrier(2)
    acc = api.account_id(engine, "gaming")
    def call(i):
        barrier.wait(timeout=10)
        try:
            return ingest.finalize(engine, api.paths(app_settings), settings=app_settings, account_id=acc,
                upload_id=uploads[i], client_request_id="same-f1-key" if same_key else f"f1-key-{i}",
                rights=ingest.ConfirmCurrent(1), title=None, candidates=None, actor="ui",
                staging_ttl_s=app_settings.staging_ttl_s, finalize_margin_s=app_settings.staging_finalize_margin_s)
        except ingest.IngestError as exc:
            return exc.code
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(call, range(2)))
    successes = [r for r in results if isinstance(r, dict)]
    assert len(successes) == (2 if same_key else 1)
    if same_key:
        assert successes[0]["id"] == successes[1]["id"]
    else:
        assert "RIGHTS_VERSION_CONFLICT" in results
    assert len(api.rows(engine, PipelineRun)) == 2 and len(api.rows(engine, Job)) == 2
    assert api.rows(engine, Artifact)[0]["rights_version"] == 2
    assert_job(engine, successes[0]["id"])


def test_unexpected_job_key_collision_never_adopts_foreign_job(client, engine, app_settings, monkeypatch):
    upload = api.staged_upload(client)
    acc = api.account_id(engine, "food")
    run_id = "Z" * 26
    with write_transaction(engine) as conn:
        enqueue_in(conn, JobSpec(stage="s1.prepare", resource_class=ResourceClass.CPU,
            payload={"account_id": acc, "run_id": "FOREIGN"}, account_id=acc,
            idempotency_key=f"s1:prepare:{run_id}:g0"))
    before = state(engine)
    monkeypatch.setattr(ingest, "new_ulid", lambda: run_id)
    response = api.finalize(client, upload)
    assert response.status_code == 503 and response.json()["detail"]["code"] == "ACTIVATION_CONFLICT"
    assert state(engine) == before


@pytest.mark.parametrize("damage", ["missing", "hash", "schema", "payload", "incomplete"])
def test_frozen_block_fails_closed(client, engine, app_settings, damage):
    run = api.finalize(client, api.staged_upload(client)).json()
    frozen = api.rows(engine, PipelineRun, PipelineRun.id == run["id"])[0]["config_snapshot"]
    block = frozen["asr_config"]
    if damage == "missing":
        del frozen["asr_config"]
    elif damage == "hash":
        block["sha256"] = "0" * 64
    elif damage == "schema":
        block["schema"] = True
    elif damage == "payload":
        block["payload"]["decode"]["beam_size"] = 99
    else:
        del block["payload"]["decode"]["beam_size"]
        block["sha256"] = hash_payload(block["payload"])
    with pytest.raises(FrozenAsrInvalid):
        for_run(frozen, app_settings.configs_dir)


@pytest.mark.parametrize("module", [transcribe, selection, rank])
def test_each_consumer_uses_run_freeze_after_toml_changes(client, engine, app_settings, monkeypatch, module):
    run_id = api.finalize(client, api.staged_upload(client)).json()["id"]
    run = api.rows(engine, PipelineRun, PipelineRun.id == run_id)[0]
    expected = for_run(run["config_snapshot"], app_settings.configs_dir)
    path = app_settings.configs_dir / "asr.toml"
    path.write_text("broken TOML = [", encoding="utf-8")
    asr_config.cache_clear()
    ctx = media_helpers.leased_ctx(app_settings, engine)
    class Observed(Exception):
        pass
    seen = []
    def observe(snapshot, directory):
        actual = for_run(snapshot, directory)
        assert actual == expected
        seen.append(actual)
        raise Observed()
    monkeypatch.setattr(module, "for_run", observe)
    attempt = module._Attempt(ctx, module.Deps(), run)
    with pytest.raises(Observed):
        attempt.execute()
    assert len(seen) == 1


CRASH_CHILD = r'''
import os, sys
from pathlib import Path
from factory.backend.database.base import make_engine
from factory.backend.pipeline import ingest
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.settings import Settings
settings=Settings(data_dir=Path(sys.argv[1]), configs_dir=Path(sys.argv[2]), disk_warning_gb=0,disk_critical_gb=0)
engine=make_engine(settings.db_url)
point, account, upload, existing=sys.argv[3:]
if point == "after_move":
    original=ingest.move_no_overwrite
    def stop(*a,**kw):
        original(*a,**kw); os._exit(91)
    ingest.move_no_overwrite=stop
elif point == "after_enqueue":
    original=ingest.enqueue_in
    def stop(*a,**kw):
        original(*a,**kw); os._exit(91)
    ingest.enqueue_in=stop
else:
    def stop(*a,**kw): os._exit(91)
    ingest.write_manifest=stop
rights=ingest.ConfirmCurrent(1) if existing=="True" else ingest.check_attestation("OWN", "I recorded this myself", None)
ingest.finalize(engine,MediaPaths(settings.media_dir),settings=settings,account_id=account,upload_id=upload,
 client_request_id="k-"+upload,rights=rights,title=None,candidates=None,actor="ui",
 staging_ttl_s=settings.staging_ttl_s,finalize_margin_s=settings.staging_finalize_margin_s)
raise AssertionError("fault point not reached")
'''


@pytest.mark.parametrize("existing,point", [(False, "after_move"), (False, "after_enqueue"),
    (False, "after_commit"), (True, "after_enqueue"), (True, "after_commit")])
def test_real_process_interruption_recovers_from_sqlite_and_source(client, engine, app_settings, existing, point):
    upload, rights = setup_branch(client, existing)
    count = len(api.rows(engine, Job))
    acc = api.account_id(engine, "gaming")
    result = subprocess.run([sys.executable, "-B", "-c", CRASH_CHILD, str(app_settings.data_dir),
        str(app_settings.configs_dir), point, acc, upload, str(existing)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 91, result.stderr
    fresh = make_engine(app_settings.db_url)
    try:
        assert len(api.rows(fresh, Job)) == count + (point == "after_commit")
        response = api.finalize(client, upload, rights)
        assert response.status_code == (200 if point == "after_commit" else 201), response.text
        run = assert_job(fresh, response.json()["id"])
        assert api.source_file(app_settings, fresh, run["source_artifact_id"]).read_bytes() == api.DATA
        assert len(api.rows(fresh, Job)) == count + 1
    finally:
        fresh.dispose()


def test_rollback_copy_never_removes_concurrent_winner(client, engine, app_settings, monkeypatch):
    upload = api.staged_upload(client)
    acc = api.account_id(engine, "gaming")
    real_enqueue, real_restore = ingest.enqueue_in, ingest._return_to_staging
    snapshot = activation.snapshot_for_new_run(engine, app_settings, acc, ingest.utcnow())
    manifest = read_manifest(api.paths(app_settings).manifest(acc, upload))
    def refuse(*args, **kwargs):
        raise ingest.IngestError("TEST_REFUSAL", "controlled rollback")
    monkeypatch.setattr(ingest, "enqueue_in", refuse)
    winner = []
    def interleave(dst, staged):
        monkeypatch.setattr(ingest, "enqueue_in", real_enqueue)
        winner.append(api.finalize(client, upload).json())
        real_restore(dst, staged)
    monkeypatch.setattr(ingest, "_return_to_staging", interleave)
    with pytest.raises(ingest.IngestError, match="controlled rollback"):
        ingest._finalize_new(engine, api.paths(app_settings), manifest, manifest.sha256,
            ingest.check_attestation("OWN", "mine", None), None, 5, "failing-key", "0"*64, "ui",
            ingest.utcnow(), snapshot)
    run = assert_job(engine, winner[0]["id"])
    assert api.source_file(app_settings, engine, run["source_artifact_id"]).read_bytes() == api.DATA


def test_api_to_real_prepare_handoff_and_cancel_is_fenced(client, engine, app_settings, generated_media):
    media_bytes = (generated_media / "plain.mp4").read_bytes()
    run_id = api.finalize(client, api.staged_upload(client, media_bytes)).json()["id"]
    ctx = media_helpers.leased_ctx(app_settings, engine)
    outcome = prepare.prepare(ctx)
    run = api.rows(engine, PipelineRun, PipelineRun.id == run_id)[0]
    jobs = api.rows(engine, Job, Job.pipeline_id == run_id)
    assert {j["stage"] for j in jobs} == {"s1.prepare", "s1.transcribe"}, outcome
    next_job = next(j for j in jobs if j["stage"] == "s1.transcribe")
    assert run["current_job_id"] == next_job["id"]
    assert JobQueue(engine).cancel(next_job["id"])
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_CANCELLED")]
    assert api.finalize(client, run["source_upload_id"]).status_code == 200
    assert len(api.rows(engine, Job, Job.pipeline_id == run_id)) == 2

@pytest.mark.parametrize("fresh,enabled,expected", [(True, True, "GPU_TURBO_FP16"),
    (False, True, "CPU_SMALL_INT8"), (True, False, "CPU_SMALL_INT8")])
def test_activation_preserves_existing_device_policy(engine, app_settings, fresh, enabled, expected):
    from datetime import timedelta
    from factory.backend.asr.device import PROBE_STATE_KEY
    from factory.backend.database.models import SystemState
    now = ingest.utcnow()
    at = now if fresh else now - timedelta(days=1)
    with write_transaction(engine) as conn:
        conn.execute(SystemState.__table__.insert().values(key=PROBE_STATE_KEY,
            value={"ok": True, "checked_at": at.isoformat()}, updated_by="test", updated_at=now))
    snapshot = activation.snapshot_for_new_run(engine, app_settings.model_copy(update={"gpu_enabled": enabled}),
        api.account_id(engine, "gaming"), now)
    assert snapshot["asr"]["profile"] == expected
    assert snapshot["asr"]["requested"]["profile"] == expected


def test_selected_gpu_model_missing_is_not_silently_replaced(client, engine, app_settings):
    from factory.backend.asr.device import PROBE_STATE_KEY
    from factory.backend.database.models import SystemState
    now = ingest.utcnow()
    with write_transaction(engine) as conn:
        conn.execute(SystemState.__table__.insert().values(key=PROBE_STATE_KEY,
            value={"ok": True, "checked_at": now.isoformat()}, updated_by="test", updated_at=now))
    config = load_asr_config(app_settings.configs_dir / "asr.toml")
    (model_dir(app_settings.asr_models_dir, "turbo", config.models["turbo"]) / "manifest.json").unlink()
    result = api.finalize(client, api.staged_upload(client))
    assert result.status_code == 503 and result.json()["detail"]["code"] == "MODEL_NOT_PREPARED"
    assert api.rows(engine, Job) == [] and api.rows(engine, PipelineRun) == []


def test_restart_preserves_full_frozen_configuration_and_requested_pin(client, engine, app_settings):
    from factory.backend.asr.snapshot import apply_restart, pin_of, verify_append_only
    run_id = api.finalize(client, api.staged_upload(client)).json()["id"]
    run = api.rows(engine, PipelineRun, PipelineRun.id == run_id)[0]
    original = run["config_snapshot"]
    config = for_run(original, app_settings.configs_dir)
    updated = apply_restart(original, from_generation=0, to_generation=1, from_stage="s1.transcribe", to_stage="s1.transcribe",
        reason="TEST_RECOVERY", job_id=run["current_job_id"], at=ingest.utcnow(),
        repin=pin_of(config.defaults.cpu, config.profile(config.defaults.cpu)))
    verify_append_only(original, updated)
    assert updated["asr_config"] == original["asr_config"]
    assert updated["asr"]["requested"] == original["asr"]["requested"]
    assert len(updated["asr"]["history"]) == 1 and original["asr"]["history"] == []


def test_prepare_rejects_missing_new_run_freeze_before_media_execution(client, engine, app_settings, monkeypatch):
    run_id = api.finalize(client, api.staged_upload(client)).json()["id"]
    run = api.rows(engine, PipelineRun, PipelineRun.id == run_id)[0]
    snapshot = copy.deepcopy(run["config_snapshot"])
    del snapshot["asr_config"]
    with write_transaction(engine) as conn:
        conn.execute(update(PipelineRun).where(PipelineRun.id == run_id).values(config_snapshot=snapshot))
    def forbidden(*args, **kwargs):
        pytest.fail("invalid frozen config reached media execution")
    monkeypatch.setattr(prepare.ff, "run", forbidden)
    outcome = prepare.prepare(media_helpers.leased_ctx(app_settings, engine))
    assert outcome["outcome"] == "RUN_CONFIG_INVALID"
    assert len(api.rows(engine, Job)) == 1
