"""S1.2a: fresh-generation redirects (plan G1), VRAM estimate propagation, the append-only re-pin history,
G2 artifact helpers and the specific reconcile outcomes (plan §5.5, §7.3). Database-level; no media, no ASR."""

from __future__ import annotations

import copy

import pytest
from sqlalchemy import select, text, update

from asr_helpers import config
from factory.backend.asr import snapshot as snap
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import current_identity
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import artifacts, stages, transition
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobContext
from test_pipeline_prepare import env, jobs_of, leased_ctx, make_run, run_row  # noqa: F401  (env is a fixture)

CFG = config()
GPU_SNAPSHOT = {"schema": 2, "ranking_mode": "DETERMINISTIC", "framing_policy": "FIT_BLUR", "language": None,
                "asr": snap.pin_of("GPU_TURBO_FP16", CFG.profile("GPU_TURBO_FP16"))}
CPU_PIN = snap.pin_of("CPU_SMALL_INT8", CFG.profile("CPU_SMALL_INT8"))


def lease(settings, engine, kind: ResourceClass) -> JobContext:
    queue = JobQueue(engine)
    got = queue.lease("W" * 26, kind)
    assert got is not None, f"no {kind} job to lease"
    queue.start(got)
    return JobContext(got, settings, engine, "W" * 26, current_identity())


def at_transcribe(env, snapshot):
    """A run owned by a leased, begun s1.transcribe job (prepare → transcribe via the real advance)."""
    settings, engine, account_id = env
    run_id, _source, _job = make_run(settings, engine, account_id, None, snapshot=snapshot)
    prep = leased_ctx(settings, engine)
    assert transition.begin(engine, run_id=run_id, job_id=prep.lease.job_id, token=prep.lease.token,
                            definition=stages.PREPARE)
    next_id = transition.advance(engine, run_id=run_id, job_id=prep.lease.job_id, token=prep.lease.token,
                                 definition=stages.PREPARE, artifacts=[])
    (job,) = jobs_of(engine, run_id, "s1.transcribe")
    assert job["id"] == next_id
    ctx = lease(settings, engine, ResourceClass(job["resource_class"]))
    assert transition.begin(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                            definition=stages.TRANSCRIBE)
    return run_id, ctx


# -- est_vram_mb propagation -------------------------------------------------------------------------


def test_advance_carries_the_pinned_profiles_vram_estimate_to_a_gpu_job(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, GPU_SNAPSHOT)
    (job,) = jobs_of(engine, run_id, "s1.transcribe")
    assert job["resource_class"] == "GPU" and job["est_vram_mb"] == 2560 and ctx.lease.est_vram_mb == 2560


def test_a_cpu_pinned_job_has_no_vram_estimate_and_a_legacy_pin_has_none_either(env):
    for snapshot in ({**GPU_SNAPSHOT, "asr": CPU_PIN},
                     {"schema": 2, "asr": {"device": "CPU", "model": "small", "compute_type": "int8"}},
                     {"schema": 2, "asr": {"device": "GPU", "model": "small", "compute_type": "float16"}}):
        run_id, ctx = at_transcribe(env, snapshot)
        assert ctx.lease.est_vram_mb is None


def test_an_explicit_estimate_overrides_the_derived_one(env):
    settings, engine, account_id = env
    run_id, _s, _j = make_run(settings, engine, account_id, None, snapshot=GPU_SNAPSHOT)
    prep = leased_ctx(settings, engine)
    transition.begin(engine, run_id=run_id, job_id=prep.lease.job_id, token=prep.lease.token, definition=stages.PREPARE)
    transition.advance(engine, run_id=run_id, job_id=prep.lease.job_id, token=prep.lease.token,
                       definition=stages.PREPARE, artifacts=[], est_vram_mb=1234)
    assert jobs_of(engine, run_id, "s1.transcribe")[0]["est_vram_mb"] == 1234


def test_stage_est_vram_function():
    assert stages.est_vram_mb(stages.TRANSCRIBE, GPU_SNAPSHOT) == 2560
    assert stages.est_vram_mb(stages.TRANSCRIBE, {"asr": CPU_PIN}) is None
    assert stages.est_vram_mb(stages.PREPARE, GPU_SNAPSHOT) is None
    assert stages.est_vram_mb(stages.TRANSCRIBE, {}) is None


# -- G1: redirect ---------------------------------------------------------------------------------------


def test_missing_asr_audio_redirects_to_prepare_under_a_fresh_generation(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})
    old_job, token = ctx.lease.job_id, ctx.lease.token
    new_id = transition.redirect(engine, run_id=run_id, job_id=old_job, token=token, current=stages.TRANSCRIBE,
                                 target=stages.PREPARE, reason="ASR_AUDIO_MISSING")
    run = run_row(engine, run_id)
    assert run["retry_generation"] == 1 and run["current_job_id"] == new_id and run["stage"] == "PREPARING"
    assert run["state"] == "RUNNING"
    (new,) = jobs_of(engine, run_id, "s1.prepare")[1:] or [None]
    assert new["id"] == new_id and new["idempotency_key"] == stages.PREPARE.key(run_id, 1)
    assert new["payload"]["generation"] == 1 and new["resource_class"] == "CPU"
    old = [j for j in jobs_of(engine, run_id, "s1.transcribe") if j["id"] == old_job][0]
    assert old["state"] == "RUNNING"                                         # untouched: the runner completes it
    assert run["config_snapshot"]["asr"]["history"][0]["reason"] == "ASR_AUDIO_MISSING"
    assert transition.reconcile_serial(engine) == []                          # the run points at the new job
    # the chain continues under the new generation: prepare g1 -> transcribe g1
    prep = leased_ctx(settings, engine)
    assert prep.lease.job_id == new_id
    assert transition.begin(engine, run_id=run_id, job_id=new_id, token=prep.lease.token, definition=stages.PREPARE)
    again = transition.advance(engine, run_id=run_id, job_id=new_id, token=prep.lease.token,
                               definition=stages.PREPARE, artifacts=[])
    keys = sorted(j["idempotency_key"] for j in jobs_of(engine, run_id))
    assert keys == sorted([stages.PREPARE.key(run_id, 0), stages.TRANSCRIBE.key(run_id, 0),
                           stages.PREPARE.key(run_id, 1), stages.TRANSCRIBE.key(run_id, 1)])
    assert run_row(engine, run_id)["current_job_id"] == again


def test_a_gpu_failure_repins_to_the_cpu_and_the_job_leaves_the_gpu_class(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, GPU_SNAPSHOT)
    new_id = transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                 current=stages.TRANSCRIBE, target=stages.TRANSCRIBE, reason="GPU_UNUSABLE",
                                 repin=CPU_PIN)
    run = run_row(engine, run_id)
    asr = run["config_snapshot"]["asr"]
    assert (asr["device"], asr["profile"]) == ("CPU", "CPU_SMALL_INT8")
    assert asr["requested"]["profile"] == "GPU_TURBO_FP16" and asr["history"][0]["kind"] == "ASR_REPIN"
    new = [j for j in jobs_of(engine, run_id, "s1.transcribe") if j["id"] == new_id][0]
    assert new["resource_class"] == "CPU" and new["est_vram_mb"] is None
    assert new["idempotency_key"] == stages.TRANSCRIBE.key(run_id, 1) != stages.TRANSCRIBE.key(run_id, 0)
    assert run["retry_generation"] == 1 and run["current_job_id"] == new_id
    cpu_ctx = leased_ctx(settings, engine)                                     # a CPU worker can lease it
    assert cpu_ctx.lease.job_id == new_id


def test_no_terminal_job_key_is_ever_reused_by_a_redirect(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, GPU_SNAPSHOT)
    first = transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                current=stages.TRANSCRIBE, target=stages.TRANSCRIBE, reason="GPU_OOM",
                                repin=snap.pin_of("GPU_SMALL_FP16", CFG.profile("GPU_SMALL_FP16")))
    with engine.begin() as c:                                                  # the old attempt's job ended
        c.execute(text("UPDATE jobs SET state = 'COMPLETED' WHERE id = :j"), {"j": ctx.lease.job_id})
    second_ctx = lease(settings, engine, ResourceClass.GPU)
    assert second_ctx.lease.job_id == first and second_ctx.lease.est_vram_mb == 1024
    assert transition.begin(engine, run_id=run_id, job_id=first, token=second_ctx.lease.token,
                            definition=stages.TRANSCRIBE)
    second = transition.redirect(engine, run_id=run_id, job_id=first, token=second_ctx.lease.token,
                                 current=stages.TRANSCRIBE, target=stages.TRANSCRIBE, reason="GPU_UNUSABLE",
                                 repin=CPU_PIN)
    keys = [j["idempotency_key"] for j in jobs_of(engine, run_id, "s1.transcribe")]
    assert len(keys) == len(set(keys)) == 3 and run_row(engine, run_id)["retry_generation"] == 2
    assert second not in (first, ctx.lease.job_id)
    history = run_row(engine, run_id)["config_snapshot"]["asr"]["history"]
    assert [h["seq"] for h in history] == [1, 2] and history[1]["from_pin"]["profile"] == "GPU_SMALL_FP16"


@pytest.mark.parametrize("case", ["wrong_job", "stale_token", "closed_run", "reclaimed"])
def test_redirect_is_fenced_and_writes_nothing_when_the_attempt_lost_the_run(env, case):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})
    job_id, token = ctx.lease.job_id, ctx.lease.token
    if case == "wrong_job":
        job_id = "X" * 26
    elif case == "stale_token":
        token = "Y" * 26
    elif case == "closed_run":
        with engine.begin() as c:
            c.execute(text("UPDATE pipeline_runs SET state = 'CANCELLED' WHERE id = :r"), {"r": run_id})
    else:
        with engine.begin() as c:
            c.execute(text("UPDATE jobs SET state = 'RETRY_SCHEDULED', lease_token = NULL WHERE id = :j"), {"j": job_id})
    before = (run_row(engine, run_id), len(jobs_of(engine, run_id)))
    assert transition.redirect(engine, run_id=run_id, job_id=job_id, token=token, current=stages.TRANSCRIBE,
                               target=stages.PREPARE, reason="ASR_AUDIO_MISSING") is None
    assert (run_row(engine, run_id), len(jobs_of(engine, run_id))) == before


def test_an_existing_key_in_the_new_generation_is_a_conflict_that_rolls_everything_back(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})
    with write_transaction(engine) as c:
        enqueue_in(c, JobSpec(stage="s1.prepare", resource_class=ResourceClass.CPU, payload={},
                              idempotency_key=stages.PREPARE.key(run_id, 1)))
    before = run_row(engine, run_id)
    with pytest.raises(transition.StageConflict):
        transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                            current=stages.TRANSCRIBE, target=stages.PREPARE, reason="ASR_AUDIO_MISSING")
    assert run_row(engine, run_id) == before


def test_the_redirect_limit_is_a_loop_guard_that_rolls_back(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})
    first = transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                current=stages.TRANSCRIBE, target=stages.PREPARE, reason="ASR_AUDIO_MISSING",
                                max_redirects=1)
    assert first
    prep = leased_ctx(settings, engine)
    transition.begin(engine, run_id=run_id, job_id=first, token=prep.lease.token, definition=stages.PREPARE)
    before = run_row(engine, run_id)
    with pytest.raises(transition.RedirectLimitExceeded):
        transition.redirect(engine, run_id=run_id, job_id=first, token=prep.lease.token, current=stages.PREPARE,
                            target=stages.PREPARE, reason="ASR_AUDIO_MISSING", max_redirects=1)
    assert run_row(engine, run_id) == before


def test_a_failure_in_the_also_callback_rolls_the_redirect_back(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})

    def boom(conn):
        raise RuntimeError("demote failed")

    before = (run_row(engine, run_id), len(jobs_of(engine, run_id)))
    with pytest.raises(RuntimeError):
        transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                            current=stages.TRANSCRIBE, target=stages.PREPARE, reason="ASR_AUDIO_MISSING", also=boom)
    assert (run_row(engine, run_id), len(jobs_of(engine, run_id))) == before


def test_restart_stage_in_reopens_a_failed_run_without_a_lease(env):
    """The primitive a later retry_run / retry_with_settings uses (N2, N12): no fence, caller's transaction."""
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})
    with engine.begin() as c:
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id)
                  .values(state="FAILED", outcome_code="LANGUAGE_DETECTION_FAILED", finished_at=utcnow()))
    with write_transaction(engine) as conn:
        run = dict(conn.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one())
        new_id = transition.restart_stage_in(conn, run=run, target=stages.TRANSCRIBE, from_stage="s1.transcribe",
                                             reason="LANGUAGE_OVERRIDE", job_id=None, language="uz", new_state="QUEUED")
    after = run_row(engine, run_id)
    assert (after["state"], after["outcome_code"], after["finished_at"]) == ("QUEUED", None, None)
    assert after["retry_generation"] == 1 and after["current_job_id"] == new_id
    assert after["config_snapshot"]["language"] == "uz"
    assert after["config_snapshot"]["asr"]["history"][0]["language_to"] == "uz"
    assert jobs_of(engine, run_id, "s1.transcribe")[-1]["payload"]["generation"] == 1


def test_redirect_stores_the_history_time_as_utc_whatever_offset_it_was_given(env):
    from datetime import datetime, timedelta, timezone

    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, GPU_SNAPSHOT)
    local = datetime(2026, 10, 20, 17, 0, tzinfo=timezone(timedelta(hours=5)))          # 12:00 UTC
    transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                        current=stages.TRANSCRIBE, target=stages.TRANSCRIBE, reason="GPU_UNUSABLE", repin=CPU_PIN,
                        now=local)
    entry = run_row(engine, run_id)["config_snapshot"]["asr"]["history"][0]
    assert entry["at"] == "2026-10-20T12:00:00+00:00"


def test_redirect_with_a_naive_time_is_rejected_before_anything_is_written(env):
    from datetime import datetime

    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, GPU_SNAPSHOT)
    before = (run_row(engine, run_id), len(jobs_of(engine, run_id)))
    with pytest.raises(ValueError, match="timezone-aware"):
        transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                            current=stages.TRANSCRIBE, target=stages.TRANSCRIBE, reason="GPU_UNUSABLE",
                            repin=CPU_PIN, now=datetime(2026, 10, 20, 12, 0))
    assert (run_row(engine, run_id), len(jobs_of(engine, run_id))) == before


def test_restart_stage_in_rejects_a_naive_time(env):
    from datetime import datetime

    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, {**GPU_SNAPSHOT, "asr": CPU_PIN})
    with write_transaction(engine) as conn:
        run = dict(conn.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one())
        with pytest.raises(ValueError, match="timezone-aware"):
            transition.restart_stage_in(conn, run=run, target=stages.PREPARE, from_stage="s1.transcribe",
                                        reason="ASR_AUDIO_MISSING", job_id=None, now=datetime(2026, 10, 20, 12, 0))
    assert run_row(engine, run_id)["retry_generation"] == 0


def test_a_repin_never_rewrites_the_requested_configuration_in_the_database(env):
    settings, engine, account_id = env
    run_id, ctx = at_transcribe(env, GPU_SNAPSHOT)
    original = copy.deepcopy(run_row(engine, run_id)["config_snapshot"])
    transition.redirect(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                        current=stages.TRANSCRIBE, target=stages.TRANSCRIBE, reason="GPU_UNUSABLE", repin=CPU_PIN)
    snap.verify_append_only(original, run_row(engine, run_id)["config_snapshot"])


# -- reconcile: specific outcomes first ------------------------------------------------------------------


@pytest.mark.parametrize("job_state,last_error,code", [
    ("DEAD_LETTER", "WORKER_STOPPED: worker process 42 is gone", "WORKER_STOPPED"),
    ("DEAD_LETTER", "WORKER_STOPPED", "WORKER_STOPPED"),
    ("CANCELLED", "GPU_DISABLED: no GPU worker could lease the job", "GPU_DISABLED"),
    ("DEAD_LETTER", "ASR_STALLED: no segment for 300 s", "ASR_STALLED"),
    ("FAILED", "ASR_STALLED: x", "ASR_STALLED"),
    ("FAILED", "RuntimeError: boom", "STAGE_FAILED"),
    ("DEAD_LETTER", None, "STAGE_DEAD_LETTER"),
    ("DEAD_LETTER", "lease expired: worker stopped sending heartbeats", "STAGE_DEAD_LETTER"),
    ("CANCELLED", "cancelled", "STAGE_CANCELLED"),
    ("FAILED", "see WORKER_STOPPED earlier", "STAGE_FAILED"),                 # the code must lead the message
    ("FAILED", "UNKNOWN_CODE: x", "STAGE_FAILED"),                            # only the declared specific codes
    ("FAILED", "worker_stopped: x", "STAGE_FAILED"),
    ("COMPLETED", "WORKER_STOPPED: stale text", "STAGE_LOST"),                # a finished job is always STAGE_LOST
])
def test_a_specific_outcome_named_by_the_dead_job_wins_over_the_generic_code(env, job_state, last_error, code):
    settings, engine, account_id = env
    run_id, _s, job_id = make_run(settings, engine, account_id, None)
    with engine.begin() as c:
        c.execute(update(Job.__table__).where(Job.id == job_id).values(state=job_state, last_error=last_error))
    assert transition.reconcile_serial(engine) == [(run_id, code)]
    assert run_row(engine, run_id)["outcome_code"] == code
    assert transition.reconcile_serial(engine) == []


def test_the_declared_specific_outcomes():
    assert transition.SPECIFIC_JOB_OUTCOMES == {"WORKER_STOPPED", "GPU_DISABLED", "ASR_STALLED"}
    assert transition.job_outcome_marker("ASR_STALLED: x") == "ASR_STALLED" and transition.job_outcome_marker(None) is None


# -- G2 helpers ----------------------------------------------------------------------------------------


def _artifact(settings, engine, account_id, data: bytes) -> tuple[MediaPaths, dict]:
    paths = MediaPaths(settings.media_dir)
    run_id, _s, _j = make_run(settings, engine, account_id, None)
    art_id = new_ulid()
    rel = paths.run_rel_path(run_id, art_id, ".wav")
    path = paths.resolve_rel(account_id, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    import hashlib

    row = {"id": art_id, "account_id": account_id, "pipeline_run_id": run_id, "artifact_class": "ASR_AUDIO",
           "state": "COMPLETE", "producer_key": art_id, "rel_path": rel, "sha256": hashlib.sha256(data).hexdigest(),
           "size_bytes": len(data), "media_type": "audio/wav", "time_domain": "SOURCE", "producer": {},
           "retention_class": "CACHE", "created_at": utcnow(), "updated_at": utcnow(), "version": 1}
    with write_transaction(engine) as c:
        c.execute(Artifact.__table__.insert().values(**row))
    return paths, row


def test_verify_complete_checks_existence_size_and_sha256(env):
    settings, engine, account_id = env
    paths, row = _artifact(settings, engine, account_id, b"abcdef" * 1000)
    assert artifacts.verify_complete(paths, account_id, row)
    path = paths.resolve_rel(account_id, row["rel_path"])
    flipped = bytearray(path.read_bytes())
    flipped[3] ^= 0x01
    path.write_bytes(bytes(flipped))                                          # same size, different bytes
    assert not artifacts.verify_complete(paths, account_id, row)
    path.write_bytes(b"short")
    assert not artifacts.verify_complete(paths, account_id, row)
    path.unlink()
    assert not artifacts.verify_complete(paths, account_id, row)


def test_demote_complete_takes_a_complete_row_out_of_complete_once(env):
    settings, engine, account_id = env
    _paths, row = _artifact(settings, engine, account_id, b"x" * 10)
    with write_transaction(engine) as c:
        assert artifacts.demote_complete(c, row["id"]) is True
        assert artifacts.demote_complete(c, row["id"]) is False
    with engine.connect() as c:
        assert c.execute(select(Artifact.state).where(Artifact.id == row["id"])).scalar_one() == "FAILED"


def test_a_regenerated_artifact_is_not_blocked_after_a_demotion(env):
    """The partial unique index (run, producer_key) WHERE state = 'COMPLETE' lets a replacement in (R6-2)."""
    settings, engine, account_id = env
    _paths, row = _artifact(settings, engine, account_id, b"x" * 10)
    with write_transaction(engine) as c:
        artifacts.demote_complete(c, row["id"])
        c.execute(Artifact.__table__.insert().values(**{**row, "id": new_ulid(), "rel_path": row["rel_path"] + ".2"}))


def test_producer_key_is_shared_with_prepare():
    from factory.backend.pipeline import prepare

    assert prepare.producer_key is artifacts.producer_key
