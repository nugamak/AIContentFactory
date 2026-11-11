"""S1.3-B: the s1.select stage on the real queue, fence, artifact rows and files (DECISIONS S1.3-B-*, S1.3-POOL-IMMUTABLE).

The runs are built through the real prepare -> transcribe -> select transitions; only the TRANSCRIPT is written by the
test (a synthetic schema-1 document under the expected key, computed here with the ASR module, independently of the
stage). The frozen selection block comes from the production builder ``select.selection_snapshot``."""

from __future__ import annotations

import copy
import dataclasses
import errno
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from asr_helpers import interval, segment, words_run
from selection_helpers import build_doc, long_doc
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from test_pipeline_prepare import artifacts_of, jobs_of, leased_ctx, make_run, run_row
from test_pipeline_prepare import env as prepare_env
from test_pipeline_redirect import CPU_PIN
from test_pipeline_transcribe import CPU_SNAPSHOT as TRANSCRIBE_SNAPSHOT
from test_pipeline_transcribe import StubEngine, deps, staged, transcripts
from test_pipeline_transcribe import env as transcribe_env

from factory.backend.asr import transcript as tr
from factory.backend.asr.config import asr_config
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import TransientJobError, classify
from factory.backend.jobs.states import ErrorClass, ResourceClass
from factory.backend.pipeline import select as sel
from factory.backend.pipeline import stages, transition
from factory.backend.pipeline import transcribe as ts
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.pipeline.prepare import ASR_PARAMS
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.selection import config as selection_config_module
from factory.backend.selection.config import SelectionConfig, canonical_json, selection_config, sha256_hex
from factory.backend.selection.pool import NoEligibleCandidates, build_pool, dumps_pool, loads_pool
from factory.backend.selection.transcript_view import TranscriptViewInvalid, view_of
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import load_handlers

PROFILE = "CPU_SMALL_INT8"
REPO_CONFIGS = Path(__file__).resolve().parent.parent / "configs"
DOC = long_doc(seed=4, minutes=6)                    # a six-minute talk: plenty of 20-60 s candidates
SHORT = build_doc([(1.0, "far too short for any clip")])
HEX = "a" * 64


def snapshot(cfg, **extra):
    """A pre-activation run snapshot (schema 2, CPU pin) with the frozen selection block from the production builder."""
    return {"schema": 2, "ranking_mode": "DETERMINISTIC", "framing_policy": "FIT_BLUR", "language": None,
            "asr": dict(CPU_PIN), "selection": sel.selection_snapshot(cfg), **extra}


def quiet(engine):
    """Cancel every job still QUEUED, so the next lease takes the job the test means (the queue is shared)."""
    with engine.connect() as c:
        waiting = c.execute(select(Job.id).where(Job.state == "QUEUED")).scalars().all()
    for job_id in waiting:
        JobQueue(engine).cancel(job_id, reason="test: not the job under test")


def source_sha(engine, run_id):
    with engine.connect() as c:
        run = c.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one()
        return c.execute(select(Artifact.sha256).where(Artifact.id == run["source_artifact_id"])).scalar_one()


def expected_key(settings, engine, run_id, language=None):
    """The TRANSCRIPT key s1.transcribe gives this run, computed with the ASR module (not with the stage under test)."""
    asr = asr_config(settings.configs_dir)
    profile = asr.profile(PROFILE)
    pin, sha = asr.models[profile.model], source_sha(engine, run_id)
    return tr.transcript_producer_key(source_sha256=sha, asr_audio_key=producer_key("ASR_AUDIO", [sha], ASR_PARAMS),
                                      language=language, model_repo=pin.repo, model_revision=pin.revision,
                                      compute_type=profile.compute_type, config=asr)


def transcript_row(settings, account_id, run_id, doc, *, key):
    data = tr.dumps(doc)
    artifact_id = new_ulid()
    paths = MediaPaths(settings.media_dir)
    rel = paths.run_rel_path(run_id, artifact_id, ".json")
    path = paths.resolve_rel(account_id, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    now = utcnow()
    return {"id": artifact_id, "account_id": account_id, "pipeline_run_id": run_id, "artifact_class": "TRANSCRIPT",
            "state": "COMPLETE", "producer_key": key, "rel_path": rel, "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data), "media_type": "application/json", "time_domain": "SOURCE",
            "producer": {"tool": "test"}, "media_info": {}, "retention_class": "KEEP_WITH_RUN", "created_at": now,
            "updated_at": now, "version": 1}


def handed_over(engine, ctx, definition, artifacts):
    """The fenced begin and advance of a stage, then the job completed as the runner completes it."""
    run_id = ctx.payload["run_id"]
    assert transition.begin(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                            definition=definition)
    next_id = transition.advance(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                 definition=definition, artifacts=artifacts)
    JobQueue(engine).complete(ctx.lease, {})
    return next_id


def at_select(env, *, doc=DOC, snap=None, key=None, transcript=True, cfg=None, media_file=None):
    """A run owned by a leased, started s1.select job, after the real prepare and transcribe transitions. The source's
    bytes are ``media_file``'s (S2.2 renders them) or, by default, unique non-media bytes."""
    settings, engine, account_id = env
    quiet(engine)
    cfg = cfg or selection_config(settings.configs_dir)
    run_id, _source, _job = make_run(settings, engine, account_id, media_file,
                                     snapshot=snap if snap is not None else snapshot(cfg))
    transcribe_id = handed_over(engine, leased_ctx(settings, engine), stages.PREPARE, [])
    ctx_t = leased_ctx(settings, engine)                                          # the CPU pin: a CPU transcribe job
    assert ctx_t.lease.job_id == transcribe_id
    rows = [transcript_row(settings, account_id, run_id, doc, key=key or expected_key(settings, engine, run_id))] \
        if transcript else []
    select_id = handed_over(engine, ctx_t, stages.TRANSCRIBE, rows)
    ctx = leased_ctx(settings, engine)
    assert ctx.lease.job_id == select_id and ctx.lease.stage == "s1.select"
    return run_id, ctx, (rows[0] if rows else None)


def run(ctx, **deps):
    return sel.run_stage(ctx, sel.Deps(**deps))


def pools(engine, run_id, state="COMPLETE"):
    return [a for a in artifacts_of(engine, run_id) if a["artifact_class"] == "CANDIDATE_POOL"
            and (state is None or a["state"] == state)]


def file_of(env, row) -> Path:
    settings, _engine, account_id = env
    return MediaPaths(settings.media_dir).resolve_rel(account_id, row["rel_path"])


def run_files(env, run_id):
    """The .json files under the run's directory: what any attempt left there, committed or not."""
    settings, _engine, account_id = env
    run_dir = MediaPaths(settings.media_dir).resolve_rel(account_id, f"runs/{run_id}/x.json").parent
    return sorted(p.name for p in run_dir.iterdir() if p.suffix == ".json")


def transcript_files(env, run_id):
    return sorted(Path(a["rel_path"]).name for a in artifacts_of(env[1], run_id) if a["artifact_class"] == "TRANSCRIPT")


def no_core(*_args):
    raise AssertionError("the core must not run here")


def back_to_select(env, run_id):
    """The run goes back to s1.select under the next generation (the move a person's retry_run makes)."""
    settings, engine, _ = env
    quiet(engine)
    with write_transaction(engine) as conn:
        run_ = conn.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one()
        job_id = transition.restart_stage_in(conn, run=run_, target=stages.SELECT, from_stage="s1.rank",
                                             reason="TEST_RETRY", job_id=None)
    ctx = leased_ctx(settings, engine)
    assert ctx.lease.job_id == job_id
    return ctx


def take_over(env, ctx):
    """A newer attempt owns the run: the stale worker's lease is handed back, leased by another worker, and begun."""
    _settings, engine, _ = env
    queue = JobQueue(engine)
    queue.release_owned_by(ctx.lease.worker_uuid, reason="test: the worker stalled")
    newer = queue.lease("N" * 26, ResourceClass.CPU)
    assert newer is not None and newer.job_id == ctx.lease.job_id and newer.token != ctx.lease.token
    queue.start(newer)
    assert transition.begin(engine, run_id=ctx.payload["run_id"], job_id=newer.job_id, token=newer.token,
                            definition=stages.SELECT)
    return newer


def direct_bytes(env, transcript, doc=DOC, cfg=None):
    """What the S1.3-A core makes of the same inputs, called directly."""
    settings = env[0]
    cfg = cfg or selection_config(settings.configs_dir)
    return dumps_pool(build_pool(view_of(doc, transcript_sha256=transcript["sha256"]), cfg))


# -- registration ---------------------------------------------------------------------------------------------------

def test_the_stage_is_registered_and_hands_over_to_the_declared_successor():
    handlers = load_handlers()
    assert handlers["s1.select"] is sel.select_candidates
    assert stages.SELECT.next_stage == "s1.rank" and "s1.rank" in handlers          # S1.3-C: rank


def test_select_reads_the_transcript_the_real_transcribe_stage_published(transcribe_env):
    settings, engine, _ = transcribe_env
    snap = {**TRANSCRIBE_SNAPSHOT, "selection": sel.selection_snapshot(selection_config(settings.configs_dir))}
    run_id, ctx_t, _audio = staged(transcribe_env, snap, frames=60 * 16000)
    starts = [2.0 + 6.0 * i for i in range(8)]                                   # eight 4.75 s utterances, 1.25 s apart
    talk = StubEngine(speech=[interval(t, t + 4.75) for t in starts],
                      segments=[segment(i, words_run(t, 12, step_s=0.4, length_s=0.35, prefix=f"u{i}w"))
                                for i, t in enumerate(starts)])
    published = ts.run_stage(ctx_t, deps(talk))
    JobQueue(engine).complete(ctx_t.lease, published)
    (transcript,) = transcripts(engine, run_id)
    ctx = leased_ctx(settings, engine)
    assert ctx.lease.job_id == published["next_job_id"] and ctx.lease.stage == "s1.select"
    out = run(ctx)
    (pool_row,) = pools(engine, run_id)
    assert out["candidate_pool"] == pool_row["id"] and pool_row["derived_from_id"] == transcript["id"]
    assert pool_row["producer"]["transcript_producer_key"] == transcript["producer_key"]
    pool = loads_pool(file_of(transcribe_env, pool_row).read_bytes())
    assert pool["inputs"]["transcript_sha256"] == transcript["sha256"] and pool["language"] == "ru"


# -- the frozen configuration (S1.3-B-SNAPSHOT) ---------------------------------------------------------------------

def test_the_builder_freezes_the_configuration_by_value():
    cfg = selection_config(REPO_CONFIGS)
    block = sel.selection_snapshot(cfg)
    assert block == {"schema": 1, "payload": cfg.payload(), "sha256": cfg.identity()}
    stored = json.loads(json.dumps({"selection": block}))                         # what the JSON column gives back
    assert sel.frozen_selection(stored) == cfg and sel.frozen_selection(stored).identity() == cfg.identity()


def bad_blocks(cfg):
    good = sel.selection_snapshot(cfg)
    floored = copy.deepcopy(cfg.payload())
    floored["exclusion"]["asr_floor_permille"] = 500
    reordered = copy.deepcopy(cfg.payload())
    reordered["lexicon"]["en"]["contrast"] = list(reversed(reordered["lexicon"]["en"]["contrast"]))
    return {
        "missing": None,
        "not an object": [good],
        "an extra key": {**good, "path": "configs/selection.toml"},
        "a missing key": {k: v for k, v in good.items() if k != "sha256"},
        "schema 2": {**good, "schema": 2},
        "schema a bool": {**good, "schema": True},
        "sha256 upper case": {**good, "sha256": good["sha256"].upper()},
        "sha256 of something else": {**good, "sha256": HEX},
        "payload not a configuration": {**good, "payload": {"meta": {}}, "sha256": sha256_hex(b"x")},
        "payload not canonical": {"schema": 1, "payload": reordered,
                                  "sha256": sha256_hex(canonical_json(reordered))},
        "a hard ASR floor": {"schema": 1, "payload": floored, "sha256": sha256_hex(canonical_json(floored))},
    }


@pytest.mark.parametrize("name", sorted(bad_blocks(selection_config(REPO_CONFIGS))))
def test_a_bad_frozen_block_is_refused(name):
    block = bad_blocks(selection_config(REPO_CONFIGS))[name]
    snap = {"schema": 2} if block is None else {"schema": 2, "selection": block}
    with pytest.raises(sel.SelectionSnapshotInvalid):
        sel.frozen_selection(snap)


@pytest.mark.parametrize("name", ["missing", "sha256 of something else", "payload not canonical", "a hard ASR floor"])
def test_a_run_with_a_bad_frozen_block_fails_run_config_invalid(prepare_env, name):
    settings, engine, _ = prepare_env
    cfg = selection_config(settings.configs_dir)
    snap = snapshot(cfg)
    block = bad_blocks(cfg)[name]
    if block is None:
        del snap["selection"]
    else:
        snap["selection"] = block
    run_id, ctx, _ = at_select(prepare_env, snap=snap)
    out = run(ctx, build=no_core)
    assert out == {"run_id": run_id, "outcome": "RUN_CONFIG_INVALID", "committed": True}
    row = run_row(engine, run_id)
    assert (row["state"], row["outcome_code"]) == ("FAILED", "RUN_CONFIG_INVALID")
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []


def test_the_stage_never_reads_the_selection_file(prepare_env, tmp_path, monkeypatch):
    settings, engine, account_id = prepare_env
    configs = tmp_path / "configs"
    shutil.copytree(settings.configs_dir, configs)
    local = settings.model_copy(update={"configs_dir": configs})
    cfg = selection_config(configs)
    run_id, ctx, _ = at_select((local, engine, account_id), cfg=cfg)
    (configs / "selection.toml").unlink()                                         # gone after the run was created

    def refuse(*_args, **_kwargs):
        raise AssertionError("a created run must not read configs/selection.toml")
    monkeypatch.setattr(selection_config_module, "load_selection_config", refuse)
    monkeypatch.setattr(selection_config_module.tomllib, "load", refuse)
    out = run(ctx)
    assert "next_job_id" in out and len(pools(engine, run_id)) == 1


def test_editing_the_file_after_creation_does_not_change_the_run(prepare_env, tmp_path):
    settings, engine, account_id = prepare_env
    configs = tmp_path / "configs"
    shutil.copytree(settings.configs_dir, configs)
    local = settings.model_copy(update={"configs_dir": configs})
    frozen = selection_config(configs)
    run_id, ctx, _ = at_select((local, engine, account_id), cfg=frozen)
    text = (configs / "selection.toml").read_text(encoding="utf-8")
    assert text.count("pause_start = 90") == 1
    (configs / "selection.toml").write_text(text.replace("pause_start = 90", "pause_start = 11"), encoding="utf-8")
    edited = selection_config.__wrapped__(configs)                                # the file as it now reads
    assert edited.identity() != frozen.identity()
    out = run(ctx)
    (pool_row,) = pools(engine, run_id)
    pool = loads_pool(file_of(prepare_env, pool_row).read_bytes())
    assert out["next_job_id"] and pool["config_sha256"] == frozen.identity() != edited.identity()
    assert pool_row["producer"]["config_sha256"] == frozen.identity()


# -- the input TRANSCRIPT (S1.3-B-INPUT) ----------------------------------------------------------------------------

def test_the_expected_transcript_becomes_exactly_one_committed_pool(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)
    out = run(ctx)
    (rank_job,) = jobs_of(engine, run_id, "s1.rank")
    (pool_row,) = pools(engine, run_id)
    cfg = selection_config(settings.configs_dir)
    assert out == {"run_id": run_id, "next_job_id": rank_job["id"], "candidate_pool": pool_row["id"],
                   "candidates": pool_row["media_info"]["candidates"],
                   "pool_identity": pool_row["producer"]["pool_identity"]}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["stage"], run_["current_job_id"]) == ("RUNNING", "FINDING_MOMENTS", rank_job["id"])
    assert rank_job["idempotency_key"] == stages.RANK.key(run_id, 0) and rank_job["resource_class"] == "CPU"
    assert rank_job["payload"] == {"run_id": run_id, "account_id": account_id, "generation": 0}
    assert "select_s" in run_["stage_timings"]
    data = file_of(prepare_env, pool_row).read_bytes()
    assert hashlib.sha256(data).hexdigest() == pool_row["sha256"] and len(data) == pool_row["size_bytes"]
    assert pool_row["rel_path"] == f"runs/{run_id}/{pool_row['id']}.json"
    assert (pool_row["state"], pool_row["media_type"], pool_row["time_domain"], pool_row["retention_class"]) == \
        ("COMPLETE", "application/json", "SOURCE", "KEEP_WITH_RUN")
    assert pool_row["derived_from_id"] == transcript["id"]
    assert pool_row["producer_key"] == sel.pool_producer_key(transcript_sha256=transcript["sha256"],
                                                             config_sha256=cfg.identity())
    producer = pool_row["producer"]
    assert producer["transcript_sha256"] == transcript["sha256"] and producer["transcript_artifact_id"] == transcript["id"]
    assert producer["transcript_producer_key"] == transcript["producer_key"] == expected_key(settings, engine, run_id)
    assert (producer["select_algo"], producer["rank_algo"], producer["pool_schema"]) == ("s1.select/1", "s1.rank/1", 1)
    assert (producer["job_id"], producer["generation"], producer["scenes_sha256"]) == (ctx.lease.job_id, 0, None)
    with engine.connect() as c:
        assert c.execute(select(ContentItem.id).where(ContentItem.pipeline_run_id == run_id)).first() is None


def test_the_pool_bytes_are_exactly_the_core_s_canonical_bytes(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)
    run(ctx)
    (pool_row,) = pools(engine, run_id)
    data = file_of(prepare_env, pool_row).read_bytes()
    assert data == direct_bytes(prepare_env, transcript)
    pool = loads_pool(data)                                                       # canonical, valid
    assert pool["inputs"] == {"transcript_sha256": transcript["sha256"], "scenes_sha256": None}
    for runtime in (ctx.lease.job_id.encode(), run_id.encode(), b"select_s", b"attempt"):
        assert runtime not in data                                                # provenance lives in the row only


def test_two_runs_with_the_same_inputs_make_the_same_bytes_and_key(prepare_env):
    _settings, engine, _ = prepare_env
    first, ctx1, t1 = at_select(prepare_env)
    run(ctx1)
    second, ctx2, t2 = at_select(prepare_env)
    run(ctx2)
    (p1,), (p2,) = pools(engine, first), pools(engine, second)
    assert t1["sha256"] == t2["sha256"] and t1["producer_key"] != t2["producer_key"]  # other sources, same bytes
    assert p1["producer_key"] == p2["producer_key"] and p1["sha256"] == p2["sha256"] and p1["id"] != p2["id"]
    assert file_of(prepare_env, p1).read_bytes() == file_of(prepare_env, p2).read_bytes()


def test_different_transcript_bytes_give_a_different_pool_key(prepare_env):
    _settings, engine, _ = prepare_env
    first, ctx1, t1 = at_select(prepare_env, doc=long_doc(seed=4, minutes=6))
    run(ctx1)
    second, ctx2, t2 = at_select(prepare_env, doc=long_doc(seed=5, minutes=6))
    run(ctx2)
    (p1,), (p2,) = pools(engine, first), pools(engine, second)
    assert t1["sha256"] != t2["sha256"] and p1["producer_key"] != p2["producer_key"]


def test_a_transcript_under_another_key_is_never_read(prepare_env):
    settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env, transcript=False)
    wrong = transcript_row(settings, prepare_env[2], run_id, DOC, key=expected_key(settings, engine, run_id, "ru"))
    with write_transaction(engine) as conn:
        conn.execute(Artifact.__table__.insert().values(**wrong))                 # a COMPLETE TRANSCRIPT, wrong key
    out = run(ctx, build=no_core)
    assert out["reason"] == "TRANSCRIPT_MISSING" and out["stage"] == "s1.transcribe"
    assert pools(engine, run_id, state=None) == []
    assert [a["state"] for a in artifacts_of(engine, run_id) if a["id"] == wrong["id"]] == ["COMPLETE"]   # untouched


def test_a_missing_transcript_sends_the_run_back_to_transcribe(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env, transcript=False)
    before = run_row(engine, run_id)["config_snapshot"]
    out = run(ctx, build=no_core)
    run_ = run_row(engine, run_id)
    (job,) = [j for j in jobs_of(engine, run_id, "s1.transcribe") if j["state"] == "QUEUED"]
    assert out == {"run_id": run_id, "redirected": job["id"], "reason": "TRANSCRIPT_MISSING", "stage": "s1.transcribe"}
    assert (run_["retry_generation"], run_["current_job_id"], run_["stage"]) == (1, job["id"], "TRANSCRIBING")
    assert job["idempotency_key"] == stages.TRANSCRIBE.key(run_id, 1)
    snap = run_["config_snapshot"]
    assert snap["selection"] == before["selection"]                               # the frozen block survives restarts
    assert snap["asr"]["history"][-1]["reason"] == "TRANSCRIPT_MISSING"


def damage_removed(path, row):
    path.unlink()
    return row


def damage_flipped(path, row):
    data = bytearray(path.read_bytes())
    data[10] ^= 1
    path.write_bytes(bytes(data))
    return row


def damage_truncated(path, row):
    path.write_bytes(path.read_bytes()[:-5])
    return row


def damage_not_json(path, row):
    data = b"not json at all"
    path.write_bytes(data)
    return {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}       # intact bytes, broken content


def damage_not_a_transcript(path, row):
    data = json.dumps({"schema": 1}).encode()
    path.write_bytes(data)
    return {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


@pytest.mark.parametrize("damage", [damage_removed, damage_flipped, damage_truncated, damage_not_json,
                                    damage_not_a_transcript], ids=lambda f: f.__name__)
def test_an_unusable_transcript_is_demoted_and_regenerated_upstream(prepare_env, damage):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)
    changes = damage(file_of(prepare_env, transcript), transcript)
    if changes is not transcript:
        with write_transaction(engine) as conn:
            conn.execute(update(Artifact.__table__).where(Artifact.id == transcript["id"]).values(**changes))
    out = run(ctx, build=no_core)
    assert out["reason"] == "TRANSCRIPT_MISSING" and run_row(engine, run_id)["retry_generation"] == 1
    assert [a["state"] for a in artifacts_of(engine, run_id) if a["id"] == transcript["id"]] == ["FAILED"]
    assert pools(engine, run_id, state=None) == []


def test_the_redirect_limit_ends_the_run(prepare_env):
    settings, engine, _ = prepare_env
    cfg = selection_config(settings.configs_dir)
    limit = asr_config(settings.configs_dir).limits.max_redirects_per_run
    pin = dict(CPU_PIN, history=[{"seq": i + 1, "kind": "STAGE_REDIRECT"} for i in range(limit)])
    run_id, ctx, _ = at_select(prepare_env, snap={**snapshot(cfg), "asr": pin}, transcript=False)
    assert run(ctx, build=no_core) == {"run_id": run_id, "outcome": "REDIRECT_LIMIT", "committed": True}
    assert run_row(engine, run_id)["outcome_code"] == "REDIRECT_LIMIT"


def test_a_document_the_core_cannot_read_is_a_contract_error(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)

    def refuse(*_args, **_kwargs):
        raise TranscriptViewInvalid(["a field the core consumes"])
    monkeypatch.setattr(sel, "view_of", refuse)
    assert run(ctx, build=no_core)["outcome"] == "TRANSCRIPT_INVALID"
    assert run_row(engine, run_id)["outcome_code"] == "TRANSCRIPT_INVALID" and pools(engine, run_id) == []


@pytest.mark.parametrize("edit, why", [
    ({"asr": dict(CPU_PIN, profile="NO_SUCH_PROFILE")}, "an unknown profile"),
    ({"asr": dict(CPU_PIN, compute_type="float16")}, "a pin that differs from its profile"),
    ({"asr": None}, "no ASR pin"),
    ({"language": "english"}, "a language that is not a code"),
])
def test_an_invalid_pin_or_language_is_run_config_invalid(prepare_env, edit, why):
    settings, engine, _ = prepare_env
    snap = {**snapshot(selection_config(settings.configs_dir)), **edit}
    if snap["asr"] is None:
        del snap["asr"]
    run_id, ctx, _ = at_select(prepare_env, transcript=False)
    with write_transaction(engine) as conn:              # such a run could not have passed prepare: set it at select
        conn.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(config_snapshot=snap))
    assert run(ctx, build=no_core)["outcome"] == "RUN_CONFIG_INVALID", why
    assert run_row(engine, run_id)["outcome_code"] == "RUN_CONFIG_INVALID"


def test_a_job_naming_another_account_is_refused(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)
    ctx.lease.payload["account_id"] = "X" * 26
    assert run(ctx, build=no_core)["outcome"] == "RUN_CONFIG_INVALID"
    assert run_row(engine, run_id)["outcome_code"] == "RUN_CONFIG_INVALID" and pools(engine, run_id) == []


def test_a_missing_source_is_source_missing(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)
    with write_transaction(engine) as conn:
        source_id = conn.execute(select(PipelineRun.source_artifact_id).where(PipelineRun.id == run_id)).scalar_one()
        conn.execute(update(Artifact.__table__).where(Artifact.id == source_id).values(state="FAILED"))
    assert run(ctx, build=no_core)["outcome"] == "SOURCE_MISSING"


# -- scenes (S1.3-B-SCENES) -----------------------------------------------------------------------------------------

def test_no_scene_input_is_used_and_the_identity_says_so(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)
    now = utcnow()
    with write_transaction(engine) as conn:                                      # a SCENES artifact exists: not wired
        conn.execute(Artifact.__table__.insert().values(
            id=new_ulid(), account_id=account_id, pipeline_run_id=run_id, artifact_class="SCENES", state="COMPLETE",
            producer_key="b" * 64, rel_path=f"runs/{run_id}/{new_ulid()}.json", sha256="c" * 64, size_bytes=2,
            producer={"tool": "test"}, retention_class="KEEP_WITH_RUN", created_at=now, updated_at=now, version=1))
    run(ctx)
    (pool_row,) = pools(engine, run_id)
    cfg = selection_config(settings.configs_dir)
    by_hand = producer_key("CANDIDATE_POOL", [transcript["sha256"]],
                           {"pool_schema": 1, "select_algo": "s1.select/1", "rank_algo": "s1.rank/1",
                            "config_sha256": cfg.identity(), "scenes_sha256": None})
    assert pool_row["producer_key"] == by_hand and pool_row["producer"]["scenes_sha256"] is None
    pool = loads_pool(file_of(prepare_env, pool_row).read_bytes())
    assert pool["inputs"]["scenes_sha256"] is None and pool["stats"]["scenes"] == "none"


# -- the producer key (S1.3-B-POOL-KEY) -----------------------------------------------------------------------------

def test_the_pool_key_changes_with_every_input_and_algorithm_and_nothing_else():
    base = dict(transcript_sha256="1" * 64, config_sha256="2" * 64)
    key = sel.pool_producer_key(**base)
    assert key == sel.pool_producer_key(**base) and len(key) == 64
    variants = [
        dict(base, transcript_sha256="3" * 64),
        dict(base, config_sha256="4" * 64),
        dict(base, select_algo="s1.select/2"),
        dict(base, rank_algo="s1.rank/2"),
        dict(base, pool_schema=2),
        dict(base, scenes_sha256="5" * 64),
        dict(base, scenes_sha256="6" * 64),
    ]
    keys = [sel.pool_producer_key(**v) for v in variants]
    assert key not in keys and len(set(keys)) == len(keys)
    assert sel.pool_producer_key(**base, scenes_sha256=None) == key               # no scenes is the explicit null


# -- reuse and repair (S1.3-B-REUSE) --------------------------------------------------------------------------------

def committed(env):
    """A run whose select committed its pool, brought back to s1.select under generation 1."""
    _settings, engine, _ = env
    run_id, ctx, transcript = at_select(env)
    JobQueue(engine).complete(ctx.lease, run(ctx))                               # as the runner does on a return
    (pool_row,) = pools(engine, run_id)
    return run_id, back_to_select(env, run_id), transcript, pool_row


def test_an_intact_committed_pool_is_reused_without_the_core(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _transcript, pool_row = committed(prepare_env)
    out = run(ctx, build=no_core)
    rank_jobs = [j for j in jobs_of(engine, run_id, "s1.rank") if j["idempotency_key"] == stages.RANK.key(run_id, 1)]
    assert out == {"run_id": run_id, "next_job_id": rank_jobs[0]["id"], "candidate_pool": pool_row["id"], "reused": True}
    assert pools(engine, run_id) == [pool_row]                                    # no second row, nothing rewritten


@pytest.mark.parametrize("damage", [damage_removed, damage_flipped, damage_truncated], ids=lambda f: f.__name__)
def test_a_broken_pool_is_re_materialised_byte_for_byte(prepare_env, damage):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript, old = committed(prepare_env)
    damage(file_of(prepare_env, old), old)
    out = run(ctx)
    (new,) = pools(engine, run_id)
    assert out["repaired"] is True and new["id"] != old["id"] and new["id"] == out["candidate_pool"]
    assert (new["producer_key"], new["sha256"]) == (old["producer_key"], old["sha256"])
    assert [a["state"] for a in artifacts_of(engine, run_id) if a["id"] == old["id"]] == ["FAILED"]
    assert new["producer"]["repair_of_sha256"] == old["sha256"]
    assert file_of(prepare_env, new).read_bytes() == direct_bytes(prepare_env, transcript)


def test_a_pool_that_cannot_be_reproduced_stops_the_run(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _transcript, old = committed(prepare_env)
    with write_transaction(engine) as conn:                                      # the committed record says other bytes
        conn.execute(update(Artifact.__table__).where(Artifact.id == old["id"]).values(sha256="0" * 64))
    out = run(ctx)
    assert out == {"run_id": run_id, "outcome": "CANDIDATE_POOL_MISMATCH", "committed": True}
    assert pools(engine, run_id) == []                                            # nothing replaced it
    assert run_row(engine, run_id)["outcome_code"] == "CANDIDATE_POOL_MISMATCH"


def test_a_canonical_pool_of_other_inputs_under_the_key_is_not_reused(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _transcript, old = committed(prepare_env)
    foreign = direct_bytes(prepare_env, {"sha256": "f" * 64})                     # a valid pool of another transcript
    file_of(prepare_env, old).write_bytes(foreign)
    with write_transaction(engine) as conn:
        conn.execute(update(Artifact.__table__).where(Artifact.id == old["id"]).values(
            sha256=hashlib.sha256(foreign).hexdigest(), size_bytes=len(foreign)))
    assert run(ctx)["outcome"] == "CANDIDATE_POOL_MISMATCH" and pools(engine, run_id) == []


def test_a_run_that_committed_the_pool_of_other_inputs_stops(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)
    other_cfg = SelectionConfig.from_data({**selection_config(settings.configs_dir).payload(),
                                           "weights": {**selection_config(settings.configs_dir).payload()["weights"],
                                                       "pause_start": 11}})
    data = direct_bytes(prepare_env, transcript, cfg=other_cfg)                   # the pool of another configuration
    stale = transcript_row(settings, account_id, run_id, DOC, key="x")            # a row and a file in this run ...
    file_of(prepare_env, stale).write_bytes(data)                                 # ... holding that pool
    stale.update(artifact_class="CANDIDATE_POOL", sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data),
                 producer_key=sel.pool_producer_key(transcript_sha256=transcript["sha256"],
                                                    config_sha256=other_cfg.identity()))
    with write_transaction(engine) as conn:
        conn.execute(Artifact.__table__.insert().values(**stale))
    out = run(ctx, build=no_core)                                                 # never reused, never a second pool:
    assert out == {"run_id": run_id, "outcome": "CANDIDATE_POOL_MISMATCH", "committed": True}   # one pool per run
    assert [p["id"] for p in pools(engine, run_id)] == [stale["id"]]


def test_reuse_needs_no_transcript_bytes(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript, pool_row = committed(prepare_env)
    file_of(prepare_env, transcript).unlink()                                     # the pool commits the transcript sha
    out = run(ctx, build=no_core)
    assert out["reused"] is True and out["candidate_pool"] == pool_row["id"]
    assert run_row(engine, run_id)["retry_generation"] == 1                       # no redirect to s1.transcribe


def test_an_interrupted_repair_keeps_its_expected_hash(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _transcript, old = committed(prepare_env)
    damage_flipped(file_of(prepare_env, old), old)

    def build_then_cancel(view, cfg):                                             # after the demotion, before the commit
        pool = build_pool(view, cfg)
        ctx.cancel.set()
        return pool
    with pytest.raises(JobCancelled):
        run(ctx, build=build_then_cancel)
    assert pools(engine, run_id) == [] and [a["state"] for a in pools(engine, run_id, state=None)] == ["FAILED"]
    out = run(back_to_select(prepare_env, run_id))                                # the demoted row names the hash
    (new,) = pools(engine, run_id)
    assert out["repaired"] is True and new["sha256"] == old["sha256"] and new["producer_key"] == old["producer_key"]
    damage_flipped(file_of(prepare_env, new), new)
    with write_transaction(engine) as conn:                                       # an earlier row now disagrees
        conn.execute(update(Artifact.__table__).where(Artifact.id == old["id"]).values(sha256="0" * 64))
    assert run(back_to_select(prepare_env, run_id))["outcome"] == "CANDIDATE_POOL_MISMATCH"
    assert pools(engine, run_id) == [new]                                         # nothing demoted, nothing replaced


# -- fencing --------------------------------------------------------------------------------------------------------

def test_a_stale_worker_cannot_commit_its_pool(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)
    newer = {}

    def build_then_lose_the_fence(view, cfg):
        newer["lease"] = take_over(prepare_env, ctx)
        return build_pool(view, cfg)
    out = run(ctx, build=build_then_lose_the_fence)
    assert out == {"skipped": "the fence was lost before the commit"}
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []
    assert run_files(prepare_env, run_id) == transcript_files(prepare_env, run_id)   # its moved file is gone again
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["current_job_id"]) == ("RUNNING", ctx.lease.job_id)   # the newer attempt owns it
    assert transition_owned(engine, run_id, newer["lease"])


def transition_owned(engine, run_id, lease):
    with write_transaction(engine) as conn:
        return transition.owns(conn, run_id=run_id, job_id=lease.job_id, token=lease.token)


def test_a_stale_worker_cannot_finish_the_reuse_transition(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _transcript, pool_row = committed(prepare_env)
    newer = {}

    def lose_the_fence_while_verifying():                                        # once: at the first hashed chunk
        if "lease" not in newer:
            newer["lease"] = take_over(prepare_env, ctx)
    ctx.check_cancelled = lose_the_fence_while_verifying                          # called while the pool is hashed
    out = run(ctx, build=no_core)
    assert out == {"skipped": "the fence was lost before the commit"}
    assert [j for j in jobs_of(engine, run_id, "s1.rank") if j["idempotency_key"] == stages.RANK.key(run_id, 1)] == []
    assert transition_owned(engine, run_id, newer["lease"]) and pools(engine, run_id) == [pool_row]


def test_a_stale_worker_cannot_record_no_eligible_candidates(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env, doc=SHORT)
    newer = {}

    def lose_the_fence_then_find_nothing(view, cfg):
        newer["lease"] = take_over(prepare_env, ctx)
        return build_pool(view, cfg)                                              # raises NoEligibleCandidates
    out = run(ctx, build=lose_the_fence_then_find_nothing)
    assert out == {"run_id": run_id, "outcome": "NO_ELIGIBLE_CANDIDATES", "committed": False}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"]) == ("RUNNING", None) and transition_owned(engine, run_id, newer["lease"])


def test_a_stale_worker_cannot_redirect_the_run(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)
    damage_flipped(file_of(prepare_env, transcript), transcript)
    newer = {}

    def lose_the_fence_while_verifying():                                        # once: at the first hashed chunk
        if "lease" not in newer:
            newer["lease"] = take_over(prepare_env, ctx)
    ctx.check_cancelled = lose_the_fence_while_verifying
    assert run(ctx, build=no_core) == {"skipped": "the fence was lost before the redirect"}
    run_ = run_row(engine, run_id)
    assert run_["retry_generation"] == 0 and transition_owned(engine, run_id, newer["lease"])
    assert [a["state"] for a in artifacts_of(engine, run_id) if a["id"] == transcript["id"]] == ["COMPLETE"]


# -- cancellation (S1.3-B-CANCEL) -----------------------------------------------------------------------------------

def test_a_cancelled_job_never_reaches_the_core(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)
    ctx.cancel.set()                                                              # what the heartbeat does on LeaseLost
    with pytest.raises(JobCancelled):
        run(ctx, build=no_core)
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []
    run_id, ctx, _ = at_select(prepare_env)
    JobQueue(engine).cancel(ctx.lease.job_id, reason="a person cancelled the run")
    assert run(ctx, build=no_core) == {"skipped": "this attempt does not own the run"}


def test_cancellation_after_the_core_writes_and_commits_nothing(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)

    def build_then_cancel(view, cfg):
        pool = build_pool(view, cfg)
        ctx.cancel.set()
        return pool
    with pytest.raises(JobCancelled):
        run(ctx, build=build_then_cancel)
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []
    assert run_files(prepare_env, run_id) == transcript_files(prepare_env, run_id)   # nothing was written at all


def test_a_job_cancelled_in_the_database_during_the_core_commits_nothing(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)

    def build_while_cancelled(view, cfg):
        JobQueue(engine).cancel(ctx.lease.job_id, reason="a person cancelled the run")
        return build_pool(view, cfg)
    assert run(ctx, build=build_while_cancelled) == {"skipped": "the fence was lost before the commit"}
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []
    assert run_files(prepare_env, run_id) == transcript_files(prepare_env, run_id)


# -- NO_ELIGIBLE_CANDIDATES (S1.3-B-NO-CANDIDATES) ------------------------------------------------------------------

def test_no_eligible_candidates_is_a_permanent_fenced_outcome(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env, doc=SHORT)
    out = run(ctx)
    assert out == {"run_id": run_id, "outcome": "NO_ELIGIBLE_CANDIDATES", "committed": True}
    JobQueue(engine).complete(ctx.lease, out)                                    # what the runner does on a return
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"]) == ("FAILED", "NO_ELIGIBLE_CANDIDATES") and run_["finished_at"]
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []
    (job,) = jobs_of(engine, run_id, "s1.select")
    assert (job["state"], job["attempts"]) == ("COMPLETED", 1)                   # completed: never retried
    assert run_id not in dict(transition.reconcile_serial(engine))                # a FAILED run is left alone
    assert sel.NO_ELIGIBLE_CANDIDATES == NoEligibleCandidates.code == "NO_ELIGIBLE_CANDIDATES"


# -- atomicity and error classes ------------------------------------------------------------------------------------

def test_the_pool_is_not_visible_before_the_fenced_commit(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)
    real = transition.advance
    seen = {}

    def inspect_then_commit(engine_, **kw):
        (row,) = kw["artifacts"]
        seen["visible"] = pools(engine, run_id, state=None)
        seen["file"] = file_of(prepare_env, row).is_file()
        return real(engine_, **kw)
    monkeypatch.setattr(sel.transition, "advance", inspect_then_commit)
    run(ctx)
    assert seen == {"visible": [], "file": True} and len(pools(engine, run_id)) == 1


def test_a_file_lost_before_the_commit_is_not_committed(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)
    real = transition.advance

    def lose_the_file_then_commit(engine_, **kw):
        file_of(prepare_env, kw["artifacts"][0]).unlink()
        return real(engine_, **kw)
    monkeypatch.setattr(sel.transition, "advance", lose_the_file_then_commit)
    with pytest.raises(TransientJobError, match="disappeared"):
        run(ctx)
    assert pools(engine, run_id, state=None) == [] and jobs_of(engine, run_id, "s1.rank") == []


def test_an_unreadable_file_is_a_transient_error_and_changes_nothing(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_select(prepare_env)

    def unreadable(*_args, **_kwargs):
        raise PermissionError("the indexer holds the file")
    monkeypatch.setattr(sel.artifacts, "verify_complete", unreadable)
    with pytest.raises(TransientJobError) as raised:
        run(ctx, build=no_core)
    assert classify(raised.value) is ErrorClass.TRANSIENT
    assert run_row(engine, run_id)["state"] == "RUNNING"
    assert [a["state"] for a in artifacts_of(engine, run_id) if a["id"] == transcript["id"]] == ["COMPLETE"]


def test_database_and_unexpected_errors_follow_the_existing_classification(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    busy = OperationalError("UPDATE ...", {}, sqlite3.OperationalError("database is locked"))
    for error, expected in ((busy, ErrorClass.TRANSIENT), (RuntimeError("an unexpected bug"), ErrorClass.PERMANENT)):
        run_id, ctx, _ = at_select(prepare_env)

        def fails(*_args, error=error, **_kwargs):
            raise error
        monkeypatch.setattr(sel.transition, "advance", fails)
        with pytest.raises(type(error)) as raised:
            run(ctx)
        monkeypatch.undo()                                                        # the next run is built normally
        assert classify(raised.value) is expected
        assert pools(engine, run_id, state=None) == [] and run_row(engine, run_id)["state"] == "RUNNING"


def test_disk_full_retries_once_then_fails_disk_full(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_select(prepare_env)

    def full(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(sel, "write_atomic", full)
    with pytest.raises(TransientJobError):
        run(ctx)
    second = JobContext(dataclasses.replace(ctx.lease, attempt=2), ctx.settings, ctx.engine, ctx.worker_uuid,
                        ctx.identity)
    assert run(second)["outcome"] == "DISK_FULL" and run_row(engine, run_id)["outcome_code"] == "DISK_FULL"
    assert pools(engine, run_id, state=None) == []
