"""S1.1d: S1 housekeeping (plan §6.4 sweeps with G4, N3 scheduling), the F3 abort shield and the SCENES
reuse hash. Production activation stays deferred: nothing here may create an s1.* job or start a run.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import timedelta
from pathlib import Path

import anyio
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select, text, update

from factory.backend.api.routes import pipeline_runs as routes
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.models import Account, Artifact, Job, PipelineRun
from factory.backend.discovery.maintenance import Maintenance
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import ingest
from factory.backend.pipeline import maintenance as pm
from factory.backend.pipeline import prepare as prep
from factory.backend.pipeline import stages
from factory.backend.pipeline.storage import Manifest, MediaPaths, read_manifest, write_manifest
from factory.backend.services.config_service import seed_from_files
from tests.test_pipeline_prepare import (  # noqa: F401  (media is a pytest fixture)
    artifacts_of,
    jobs_of,
    leased_ctx,
    make_run,
    media,
    media_settings,
    run_row,
    tools_or_skip,
)

DAY = 24 * 3600


@pytest.fixture
def env(migrated, tmp_path):
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    with engine.connect() as c:
        ids = dict(c.execute(select(Account.slug, Account.id)).all())
    from tests.activation_helpers import activation_settings
    yield activation_settings(media_settings(migrated), tmp_path / "activation"), engine, ids["gaming"], ids["food"]
    engine.dispose()


def age(path: Path, seconds: float) -> None:
    """Make a file or directory look ``seconds`` old (mtime), the way an old attempt would."""
    t = time.time() - seconds
    os.utime(path, (t, t))


def manifest(settings, account_id, *, state="STAGED", age_s=0.0, with_part=False, with_bin=False) -> str:
    paths = MediaPaths(settings.media_dir)
    upload_id = new_ulid()
    created = utcnow() - timedelta(seconds=age_s)
    write_manifest(paths.manifest(account_id, upload_id), Manifest(
        upload_id=upload_id, account_id=account_id, state=state, size=3, original_name="a.mp4", ext=".mp4",
        created_at=created.isoformat(), sha256="0" * 64 if state == "STAGED" else None))
    if with_part:
        paths.part(account_id, upload_id).write_bytes(b"abc")
    if with_bin:
        paths.staged(account_id, upload_id).write_bytes(b"abc")
    return upload_id


def run_maintenance(settings, engine):
    return pm.run_once(settings, engine)


# -- G4 / staging sweep (plan §6.4) -------------------------------------------------------------------


def test_expired_reservations_are_removed_and_fresh_ones_kept(env):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    old = manifest(settings, acc, state="RESERVED", age_s=DAY + 60, with_part=True)
    old_failed = manifest(settings, acc, state="FAILED", age_s=DAY + 60)
    old_staged = manifest(settings, acc, state="STAGED", age_s=DAY + 60, with_bin=True)
    fresh = manifest(settings, acc, state="RESERVED", age_s=60, with_part=True)
    fresh_staged = manifest(settings, acc, state="STAGED", age_s=60, with_bin=True)
    run_maintenance(settings, engine)
    for gone in (old, old_failed, old_staged):
        assert not paths.manifest(acc, gone).exists()
    assert not paths.part(acc, old).exists() and not paths.staged(acc, old_staged).exists()
    assert paths.manifest(acc, fresh).exists() and paths.part(acc, fresh).exists()
    assert paths.staged(acc, fresh_staged).exists() and read_manifest(paths.manifest(acc, fresh_staged)).state == "STAGED"


def test_the_ttl_is_the_boundary(env):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    inside = manifest(settings, acc, state="STAGED", age_s=DAY - 120, with_bin=True)    # finalize margin passed,
    run_maintenance(settings, engine)                                                     # TTL not yet
    assert paths.staged(acc, inside).exists()
    tight = settings.model_copy(update={"staging_ttl_s": 60.0, "staging_finalize_margin_s": 30.0})
    pm.run_once(tight, engine)
    assert not paths.staged(acc, inside).exists()


@pytest.fixture
def client(env, tmp_path):
    settings, engine, acc, food = env
    app_settings = settings.model_copy(update={"disk_warning_gb": 0.0, "disk_critical_gb": 0.0})
    from factory.backend.api.app import create_app

    with TestClient(create_app(app_settings, ui_dir=tmp_path / "no-ui")) as c:
        yield c


UI = {"X-Factory-Request": "1"}


def finalized_upload(client, data=b"real bytes of a file", slug="gaming") -> tuple[str, dict]:
    upload_id = client.post(f"/api/accounts/{slug}/pipeline-runs/uploads", headers=UI,
                            json={"size": len(data), "name": "a.mp4"}).json()["upload_id"]
    client.put(f"/api/accounts/{slug}/pipeline-runs/uploads/{upload_id}",
               headers={**UI, "Content-Type": "application/octet-stream"}, content=data)
    run = client.post(f"/api/accounts/{slug}/pipeline-runs", headers={**UI, "Idempotency-Key": f"k-{upload_id}"},
                      json={"upload_id": upload_id, "rights": {"class": "OWN", "basis": "mine"}}).json()
    return upload_id, run


def test_a_finalized_source_survives_every_sweep_even_with_a_stale_manifest(env, client):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    upload_id, run = finalized_upload(client)
    src = paths.resolve_rel(acc, f"src/{upload_id}.mp4")
    m = read_manifest(paths.manifest(acc, upload_id))
    m.state, m.created_at = "STAGED", (utcnow() - timedelta(seconds=3 * DAY)).isoformat()   # stale, never marked
    write_manifest(paths.manifest(acc, upload_id), m)
    paths.staged(acc, upload_id).write_bytes(b"leftover duplicate copy")
    age(src, 3 * DAY)
    run_maintenance(settings, engine)
    run_maintenance(settings, engine)
    assert src.read_bytes() == b"real bytes of a file"                              # the source is untouched
    assert not paths.staged(acc, upload_id).exists() and not paths.manifest(acc, upload_id).exists()
    assert run_row(engine, run["id"])["state"] == "QUEUED"


def test_a_staged_copy_of_a_finalized_upload_goes_before_the_ttl(env, client):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    upload_id, _run = finalized_upload(client)
    paths.staged(acc, upload_id).write_bytes(b"duplicate copy left by a locked unlink")
    run_maintenance(settings, engine)
    assert not paths.staged(acc, upload_id).exists()


# -- G4 / orphan files under src/ and runs/ ----------------------------------------------------------


def orphan_src(settings, acc, *, age_s, manifest_age_s=None) -> Path:
    paths = MediaPaths(settings.media_dir)
    upload_id = new_ulid()
    path = paths.resolve_rel(acc, f"src/{upload_id}.mp4")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"moved, never committed")
    age(path, age_s)
    if manifest_age_s is not None:
        write_manifest(paths.manifest(acc, upload_id), Manifest(
            upload_id=upload_id, account_id=acc, state="STAGED", size=3, original_name=None, ext=".mp4",
            created_at=(utcnow() - timedelta(seconds=manifest_age_s)).isoformat(), sha256="0" * 64))
    return path


def test_a_true_src_orphan_goes_only_after_the_ttl_and_its_upload_expiry(env):
    settings, engine, acc, _ = env
    young = orphan_src(settings, acc, age_s=60)
    pending = orphan_src(settings, acc, age_s=2 * DAY, manifest_age_s=60)      # its finalize may still commit
    dead = orphan_src(settings, acc, age_s=2 * DAY)
    expired = orphan_src(settings, acc, age_s=2 * DAY, manifest_age_s=2 * DAY)
    run_maintenance(settings, engine)
    assert young.exists() and pending.exists()
    assert not dead.exists() and not expired.exists()


def test_files_owned_by_artifact_rows_are_never_swept(env, client):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    upload_id, run = finalized_upload(client)
    src = paths.resolve_rel(acc, f"src/{upload_id}.mp4")
    age(src, 10 * DAY)
    # a run-owned artifact row (any state) also protects its file
    art_id = new_ulid()
    rel = f"runs/{run['id']}/{art_id}.json"
    out = paths.resolve_rel(acc, rel)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("{}")
    age(out, 10 * DAY)
    now = utcnow()
    with write_transaction(engine) as c:
        c.execute(Artifact.__table__.insert().values(
            id=art_id, account_id=acc, pipeline_run_id=run["id"], artifact_class="SCENES", state="FAILED",
            producer_key="k", rel_path=rel, sha256="0" * 64, size_bytes=2, producer={}, retention_class="KEEP_WITH_RUN",
            created_at=now, updated_at=now, version=1))
        c.execute(text("UPDATE pipeline_runs SET state = 'FAILED' WHERE id = :r"), {"r": run["id"]})
    run_maintenance(settings, engine)
    assert src.exists() and out.exists()


def run_with_job(settings, engine, acc, *, job_state):
    run_id, _source, job_id = make_run(settings, engine, acc, None)
    with engine.begin() as c:
        c.execute(text("UPDATE pipeline_runs SET state = 'RUNNING' WHERE id = :r"), {"r": run_id})
        c.execute(text("UPDATE jobs SET state = :s, lease_token = :t WHERE id = :j"),
                  {"s": job_state, "t": "T" * 26 if job_state in ("LEASED", "RUNNING") else None, "j": job_id})
    return run_id, job_id


def run_file(settings, acc, run_id, *, age_s) -> Path:
    path = MediaPaths(settings.media_dir).resolve_rel(acc, f"runs/{run_id}/{new_ulid()}.wav")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"an attempt's output")
    age(path, age_s)
    return path


def test_a_live_attempts_unreferenced_output_is_kept_until_nothing_can_commit_it(env):
    settings, engine, acc, _ = env
    live_run, live_job = run_with_job(settings, engine, acc, job_state="RUNNING")
    held = run_file(settings, acc, live_run, age_s=10 * DAY)                    # old, but a held job may commit it
    idle_run, _ = run_with_job(settings, engine, acc, job_state="RETRY_SCHEDULED")
    stale = run_file(settings, acc, idle_run, age_s=600)                        # the attempt that wrote it is gone
    fresh = run_file(settings, acc, idle_run, age_s=1)                          # younger than the lease timeout
    run_maintenance(settings, engine)
    assert held.exists() and fresh.exists() and not stale.exists()
    with engine.begin() as c:                                                    # the live run ends ...
        c.execute(text("UPDATE pipeline_runs SET state = 'COMPLETED' WHERE id = :r"), {"r": live_run})
    run_maintenance(settings, engine)
    assert held.exists()                       # ... but its job still holds the lease and may commit (S2.2-SWEEP)
    with engine.begin() as c:                                                    # the attempt ends
        c.execute(text("UPDATE jobs SET state = 'COMPLETED', lease_token = NULL WHERE id = :j"), {"j": live_job})
    run_maintenance(settings, engine)
    assert not held.exists()


def test_sweeps_stay_inside_their_account_and_tolerate_missing_state(env, client):
    settings, engine, gaming, food = env
    paths = MediaPaths(settings.media_dir)
    upload_id, _run = finalized_upload(client, slug="food")
    food_src = paths.resolve_rel(food, f"src/{upload_id}.mp4")
    # the same file name in another account has no row there: only that copy is an orphan
    twin = paths.resolve_rel(gaming, f"src/{upload_id}.mp4")
    twin.parent.mkdir(parents=True, exist_ok=True)
    twin.write_bytes(b"x")
    for f in (food_src, twin):
        age(f, 3 * DAY)
    # a runs/ directory of a run that does not exist, a manifest with garbage, a non-ULID file
    ghost = paths.resolve_rel(gaming, f"runs/{new_ulid()}/{new_ulid()}.wav")
    ghost.parent.mkdir(parents=True)
    ghost.write_bytes(b"x")
    age(ghost, 3 * DAY)
    junk = paths.staging_dir(gaming) / f"{new_ulid()}.json"
    junk.parent.mkdir(parents=True, exist_ok=True)
    junk.write_text("not json")
    other = paths.account_dir(gaming) / "src" / "notes.txt"
    other.write_text("not ours")
    age(other, 30 * DAY)
    result = run_maintenance(settings, engine)
    assert all(v is not None for v in result.values()), result                # no part crashed
    assert food_src.exists() and not twin.exists() and not ghost.exists() and other.exists()
    assert junk.exists()                                                       # stray file younger than the TTL
    assert run_maintenance(settings, engine)["orphans"] == 0                   # idempotent


def test_process_local_upload_locks_are_not_consulted(env, client):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    upload_id = manifest(settings, acc, state="RESERVED", age_s=2 * DAY, with_part=True)
    client.app.state.upload_locks = {upload_id: [object(), 1]}                  # "held" in the API process
    run_maintenance(settings, engine)
    assert not paths.manifest(acc, upload_id).exists()                         # the TTL rule decided


# -- attempt directories ------------------------------------------------------------------------------


def test_daily_sweep_waits_for_terminal_job_and_only_removes_its_old_cut(env):
    settings, engine, acc, _ = env
    with engine.begin() as conn:
        job = enqueue_in(conn, JobSpec("creative.daily.assembly", ResourceClass.CPU, {}, account_id=acc)).job_id
        other = enqueue_in(conn, JobSpec("creative.daily.script", ResourceClass.CPU, {}, account_id=acc)).job_id

    def fragment(key, name, seconds=3600):
        folder = settings.temp_dir / key / name
        folder.mkdir(parents=True)
        wav = folder / "line-2.wav"
        wav.write_bytes(b"test")
        age(folder, seconds)
        return wav

    prefix = f"cut-{job[-8:]}-"
    stale = fragment(job, prefix + "8_234xyz")
    keep = [fragment(job, prefix + "abcdabcd", 0), fragment(job, "tmpr1dq4303"),
            fragment(job, prefix + "backup"), fragment(job, "cut-foreignx-abcdefgh"),
            fragment(other, f"cut-{other[-8:]}-abcdefgh")]
    for state in ("LEASED", "RUNNING", "RETRY_SCHEDULED", "COMPLETED"):
        with engine.begin() as conn:
            conn.execute(update(Job).where(Job.id.in_([job, other])).values(state=state))
        done = state == "COMPLETED"
        assert pm.sweep_attempt_dirs(settings, engine) == int(done)
        assert stale.exists() == (not done)
        assert all(path.read_bytes() == b"test" for path in keep)
    assert pm.sweep_attempt_dirs(settings, engine) == 0


def test_daily_sweep_never_follows_a_redirected_job_directory(env, tmp_path):
    settings, engine, acc, _ = env
    with engine.begin() as conn:
        job = enqueue_in(conn, JobSpec("creative.daily.assembly", ResourceClass.CPU, {}, account_id=acc)).job_id
        conn.execute(update(Job).where(Job.id == job).values(state="FAILED"))
    outside = tmp_path / "keep"
    candidate = outside / f"cut-{job[-8:]}-abcdefgh"
    candidate.mkdir(parents=True)
    (candidate / "line.wav").write_bytes(b"untouched")
    age(candidate, 3600)
    link = settings.temp_dir / job
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        assert pm.sweep_attempt_dirs(settings, engine) == 0
        assert (candidate / "line.wav").read_bytes() == b"untouched"
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()


def test_stale_attempt_dirs_go_and_the_live_attempt_stays(env):
    settings, engine, acc, _ = env
    run_id, job_id = run_with_job(settings, engine, acc, job_state="RUNNING")
    base = settings.temp_dir / job_id
    live, stale = base / ("T" * 8), base / "OLDTOKEN"
    for d in (live, stale):
        d.mkdir(parents=True)
        (d / "asr_audio.wav").write_bytes(b"x")
        age(d, 3600)
    other_job = settings.temp_dir / new_ulid() / "SOMETOKN"                    # unknown job: not ours to judge
    other_job.mkdir(parents=True)
    age(other_job, 3600)
    run_maintenance(settings, engine)
    assert live.exists() and not stale.exists() and other_job.exists()
    with engine.begin() as c:
        c.execute(text("UPDATE jobs SET state = 'COMPLETED', lease_token = NULL WHERE id = :j"), {"j": job_id})
    run_maintenance(settings, engine)
    assert not base.exists()


# -- F3: the abort cleanup survives request cancellation ---------------------------------------------


def test_a_cancelled_request_still_removes_its_partial_upload(env):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    upload_id = ingest.reserve(paths, account_id=acc, size=10, name="a.mp4", max_bytes=100, disk_critical_gb=0.0,
                               staging_ttl_s=settings.staging_ttl_s)["upload_id"]
    writer = ingest.begin_stage(paths, account_id=acc, upload_id=upload_id, content_length=10)
    writer.write(b"half")
    seen: dict[str, bool] = {}

    async def request():
        with anyio.CancelScope() as scope:
            scope.cancel()                                          # the client went away mid-transfer
            await routes._abort_upload(paths, writer, account_id=acc, upload_id=upload_id, reason="disconnected")
            seen["cleanup_returned"] = True
            await anyio.sleep(0)                                    # the cancellation is still delivered
            seen["not_cancelled"] = True
        seen["cancel_caught"] = scope.cancelled_caught

    anyio.run(request)
    assert seen == {"cleanup_returned": True, "cancel_caught": True}
    assert not paths.part(acc, upload_id).exists()
    assert read_manifest(paths.manifest(acc, upload_id)).state == "FAILED"


def test_the_route_uses_the_shielded_cleanup():
    import inspect

    source = inspect.getsource(routes.upload_bytes)
    assert "_abort_upload(" in source and "ingest.abort_stage" not in source


# -- SCENES reuse is hash-checked ------------------------------------------------------------------


def _again(settings, engine, acc, run_id, generation):
    with write_transaction(engine) as c:
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id)
                  .values(retry_generation=generation, state="QUEUED"))
        job = enqueue_in(c, JobSpec(stage="s1.prepare", resource_class=ResourceClass.CPU, payload={"run_id": run_id},
                                    idempotency_key=stages.PREPARE.key(run_id, generation), pipeline_id=run_id,
                                    account_id=acc))
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(current_job_id=job.job_id))
        c.execute(text("UPDATE jobs SET state = 'COMPLETED' WHERE stage = 's1.transcribe' AND pipeline_id = :r"),
                  {"r": run_id})
    return prep.prepare(leased_ctx(settings, engine))


def test_a_same_size_corrupted_scenes_file_is_not_reused_but_a_valid_one_is(env, media):
    settings, engine, acc, _ = env
    tools_or_skip(settings)
    run_id, _s, _j = make_run(settings, engine, acc, media / "plain.mp4")
    first = prep.prepare(leased_ctx(settings, engine))
    second = _again(settings, engine, acc, run_id, 1)                         # intact: both reused
    assert second["reused"] == ["ASR_AUDIO", "SCENES"] and second["scenes"] == first["scenes"]
    [row] = [a for a in artifacts_of(engine, run_id) if a["artifact_class"] == "SCENES"]
    path = MediaPaths(settings.media_dir).resolve_rel(acc, row["rel_path"])
    data = bytearray(path.read_bytes())
    data[-2] = ord("9") if data[-2] != ord("9") else ord("8")                 # same size, other bytes
    path.write_bytes(bytes(data))
    assert hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]
    third = _again(settings, engine, acc, run_id, 2)
    assert third["reused"] == ["ASR_AUDIO"] and third["scenes"] != first["scenes"]


# -- N3 is scheduled through the existing maintenance tick ------------------------------------------


@pytest.mark.parametrize("job_state,code", [("FAILED", "STAGE_FAILED"), ("DEAD_LETTER", "STAGE_DEAD_LETTER"),
                                            ("CANCELLED", "STAGE_CANCELLED"), ("COMPLETED", "STAGE_LOST")])
def test_the_supervisor_maintenance_tick_closes_runs_behind_dead_jobs(env, job_state, code):
    settings, engine, acc, _ = env
    run_id, job_id = run_with_job(settings, engine, acc, job_state=job_state)
    Maintenance(settings, engine).tick()                                      # what the supervisor calls
    assert run_row(engine, run_id)["state"] == "FAILED" and run_row(engine, run_id)["outcome_code"] == code
    Maintenance(settings, engine).tick()                                      # idempotent
    assert run_row(engine, run_id)["outcome_code"] == code


def test_maintenance_never_touches_a_moved_run_or_a_pre_activation_run(env, client):
    settings, engine, acc, _ = env
    moved, old_job = run_with_job(settings, engine, acc, job_state="FAILED")
    with write_transaction(engine) as c:
        newer = enqueue_in(c, JobSpec(stage="s1.transcribe", resource_class=ResourceClass.CPU, payload={},
                                      idempotency_key=stages.TRANSCRIBE.key(moved, 0))).job_id
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == moved).values(current_job_id=newer))
    # Explicit legacy development row: finalize now creates active runs.
    pre_id, legacy_job = run_with_job(settings, engine, acc, job_state="QUEUED")
    with write_transaction(engine) as c:
        c.execute(update(PipelineRun).where(PipelineRun.id == pre_id).values(
            state="QUEUED", current_job_id=None, config_snapshot={"schema": 1}))
    pre = {"id": pre_id}
    jobs_before = {r["id"] for r in jobs_of(engine, moved)}
    Maintenance(settings, engine).tick()
    assert run_row(engine, moved)["state"] == "RUNNING" and run_row(engine, moved)["current_job_id"] == newer
    pre_row = run_row(engine, pre["id"])
    assert pre_row["state"] == "QUEUED" and pre_row["current_job_id"] is None
    assert {r["id"] for r in jobs_of(engine, moved)} == jobs_before


def test_maintenance_never_creates_s1_jobs_or_starts_runs(env, client):
    settings, engine, acc, _ = env
    for _ in range(2):
        finalized_upload(client, data=os.urandom(64))
    manifest(settings, acc, state="STAGED", age_s=3 * DAY, with_bin=True)
    with engine.connect() as c:
        before = c.execute(text("SELECT COUNT(*) FROM jobs")).scalar()
    for _ in range(3):
        Maintenance(settings, engine).tick()                                  # a fresh instance runs at once
    with engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM jobs WHERE stage LIKE 's1.%'")).scalar() == before
        assert c.execute(text("SELECT COUNT(*) FROM jobs")).scalar() == before
        states = set(c.execute(select(PipelineRun.state)).scalars())
    assert states == {"QUEUED"}


# -- deferred activation regression --------------------------------------------------------------


def test_finalize_enqueues_only_prepare_and_the_paid_path_is_unreachable(env, client):
    settings, engine, acc, _ = env
    _upload, run = finalized_upload(client)
    assert run["state"] == "QUEUED" and run_row(engine, run["id"])["current_job_id"] is not None
    with engine.connect() as c:
        assert c.execute(select(Job.stage)).scalars().all() == ["s1.prepare"]
    upload_id = client.post("/api/accounts/gaming/pipeline-runs/uploads", headers=UI,
                            json={"size": 3, "name": "b.mp4"}).json()["upload_id"]
    client.put(f"/api/accounts/gaming/pipeline-runs/uploads/{upload_id}",
               headers={**UI, "Content-Type": "application/octet-stream"}, content=b"xyz")
    r = client.post("/api/accounts/gaming/pipeline-runs", headers={**UI, "Idempotency-Key": "paid-opt-in-1"},
                    json={"upload_id": upload_id, "rights": {"class": "OWN", "basis": "mine"},
                          "ai_ranking": {"allow_with_paid_confirmation": True}})
    assert r.status_code == 422                                                # no paid opt-in field exists
    assert "AWAITING_PAID_AI_APPROVAL" not in Path(pm.__file__).read_text(encoding="utf-8")
    assert "s1.rank_ai" not in stages.BY_JOB_STAGE


def test_maintenance_code_never_enqueues():
    source = Path(pm.__file__).read_text(encoding="utf-8")
    assert "enqueue_in" not in source and "JobSpec" not in source and "JobQueue" not in source
    assert "transition.advance" not in source and "transition.begin" not in source



@pytest.mark.parametrize("created_at", ["", "not-a-date", "2026-01-01T00:00:00"])     # garbage, naive
def test_a_malformed_manifest_never_stops_the_other_accounts(env, created_at):
    settings, engine, gaming, food = env
    paths = MediaPaths(settings.media_dir)
    bad = {}
    for acc in (gaming, food):                                  # a bad manifest in each account, whatever the order
        bad[acc] = manifest(settings, acc, state="RESERVED", age_s=60, with_part=True)
        raw = json.loads(paths.manifest(acc, bad[acc]).read_text(encoding="utf-8"))
        raw["created_at"] = created_at
        paths.manifest(acc, bad[acc]).write_text(json.dumps(raw), encoding="utf-8")
    old = {acc: manifest(settings, acc, state="RESERVED", age_s=DAY + 60, with_part=True) for acc in (gaming, food)}
    stray_src = paths.resolve_rel(gaming, f"src/{bad[gaming]}.mp4")              # an src file sharing that stem
    stray_src.parent.mkdir(parents=True, exist_ok=True)
    stray_src.write_bytes(b"x")
    age(stray_src, 3 * DAY)
    result = run_maintenance(settings, engine)
    assert result["staging"] is not None and result["orphans"] is not None, result
    for acc in (gaming, food):
        assert not paths.manifest(acc, old[acc]).exists()
        assert paths.part(acc, bad[acc]).exists()             # unusable manifest: kept until the files age out
    assert not stray_src.exists()                             # treated like no manifest: the TTL by mtime decides


def test_a_locked_data_file_keeps_its_manifest(env, monkeypatch):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)
    upload_id = manifest(settings, acc, state="RESERVED", age_s=DAY + 60, with_part=True)
    real = pm._remove
    monkeypatch.setattr(pm, "_remove", lambda f: False if f.suffix == ".part" else real(f))   # still open
    run_maintenance(settings, engine)
    assert paths.part(acc, upload_id).exists() and paths.manifest(acc, upload_id).exists()
    monkeypatch.setattr(pm, "_remove", real)
    run_maintenance(settings, engine)                         # next tick, the file closed
    assert not paths.part(acc, upload_id).exists() and not paths.manifest(acc, upload_id).exists()


def test_the_runs_current_job_counts_as_holding_it(env):
    settings, engine, acc, _ = env
    run_id, job_id = run_with_job(settings, engine, acc, job_state="RUNNING")
    with engine.begin() as c:                                 # a job linked only through current_job_id
        c.execute(text("UPDATE jobs SET pipeline_id = NULL WHERE id = :j"), {"j": job_id})
        c.execute(text("UPDATE pipeline_runs SET current_job_id = :j WHERE id = :r"), {"j": job_id, "r": run_id})
    output = run_file(settings, acc, run_id, age_s=10 * DAY)
    run_maintenance(settings, engine)
    assert output.exists()


def test_a_failing_abort_never_replaces_the_cancellation(env, monkeypatch):
    settings, engine, acc, _ = env
    paths = MediaPaths(settings.media_dir)

    def broken(*_a, **_k):
        raise OSError("locked")

    monkeypatch.setattr(ingest, "abort_stage", broken)
    seen: dict[str, bool] = {}

    async def request():
        with anyio.CancelScope() as scope:
            scope.cancel()
            await routes._abort_upload(paths, object(), account_id=acc, upload_id=new_ulid(), reason="x")
            seen["cleanup_returned"] = True
            await anyio.sleep(0)
            seen["not_cancelled"] = True
        seen["cancel_caught"] = scope.cancelled_caught

    anyio.run(request)
    assert seen == {"cleanup_returned": True, "cancel_caught": True}
