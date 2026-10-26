"""S1.3-C: the s1.rank stage, the fenced fan-out and reconcile_fanout on the real queue, fence, rows and files
(DECISIONS S1.3-C-*, S1.3-POOL-IMMUTABLE, S1.3-CANDIDATE-COUNT, S1.3-RANK-PROVENANCE).

Every run goes through the real prepare -> transcribe -> select transitions and the real s1.select stage, which commits
the pool; only the TRANSCRIPT is written by the test (the S1.3-B harness). Failures inside the fan-out transaction are
injected with SQLite triggers, so the production transaction itself is what has to roll back."""

from __future__ import annotations

import hashlib
import inspect
import json
import shutil
import sqlite3
import threading

import pytest
from selection_helpers import config_with, long_doc
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from test_pipeline_prepare import env as prepare_env
from test_pipeline_prepare import jobs_of, leased_ctx, run_row
from test_pipeline_redirect import CPU_PIN
from test_pipeline_select import DOC, at_select, damage_flipped, damage_removed, damage_truncated, file_of, pools
from test_pipeline_select import run as run_select
from test_pipeline_select import snapshot as select_snapshot

from factory.backend.asr.config import asr_config
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue, JobSpec, LeaseLost, enqueue_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError, classify
from factory.backend.jobs.states import ErrorClass, JobState, ResourceClass
from factory.backend.pipeline import maintenance, stages, transition
from factory.backend.pipeline import preview as pv
from factory.backend.pipeline import rank as rk
from factory.backend.pipeline import select as sel
from factory.backend.selection import config as selection_config_module
from factory.backend.selection.config import selection_config
from factory.backend.selection.pool import build_pool, dumps_pool, loads_pool
from factory.backend.selection.rank import rank_pool
from factory.backend.selection.transcript_view import view_of
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.runner import Worker

CAPTION = "captions/default@1"
FEW = long_doc(seed=4, minutes=2)                    # a two-minute talk: a pool of three candidates, three picks
REORDERING = long_doc(seed=2, minutes=6)             # the committed proximity penalty reorders the raw candidate list


def snapshot(cfg, **extra):
    """The S1.3-B pre-activation snapshot plus the frozen caption preset reference (S1.3-C-CAPTION)."""
    return select_snapshot(cfg, **{"caption_preset_ref": CAPTION, **extra})


def at_rank(env, *, snap=None, cfg=None, **kw):
    """A run owned by a leased, started s1.rank job, after the real s1.select committed its pool."""
    settings, engine, _ = env
    cfg = cfg or selection_config(settings.configs_dir)
    run_id, ctx_s, transcript = at_select(env, snap=snap if snap is not None else snapshot(cfg), cfg=cfg, **kw)
    out = run_select(ctx_s)
    JobQueue(engine).complete(ctx_s.lease, out)                                  # as the runner does on a return
    ctx = leased_ctx(settings, engine)
    assert ctx.lease.job_id == out["next_job_id"] and ctx.lease.stage == "s1.rank"
    return run_id, ctx, transcript


def run(ctx, **deps):
    return rk.run_stage(ctx, rk.Deps(**deps))


def fanned_out(env, **kw):
    """A run after a committed fan-out, its rank job completed as the runner completes it."""
    run_id, ctx, transcript = at_rank(env, **kw)
    out = run(ctx)
    JobQueue(env[1]).complete(ctx.lease, out)
    return run_id, out, transcript


def no_rank(*_args):
    raise AssertionError("the ranking must not run here")


def items_of(engine, run_id):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(select(ContentItem.__table__).where(ContentItem.pipeline_run_id == run_id)
                                           .order_by(ContentItem.rank)).mappings()]


def previews_of(engine, run_id):
    return jobs_of(engine, run_id, "s1.preview")


def the_pool(env, run_id):
    (row,) = pools(env[1], run_id)
    return row, loads_pool(file_of(env, row).read_bytes())


def logical(engine, run_id):
    """What identifies the run's items logically (S1.3-C-ITEMS): never the technical ids."""
    return [(i["rank"], i["pool_candidate_id"], i["source_start_us"], i["source_end_us"], i["order_value"], i["label"])
            for i in items_of(engine, run_id)]


def nothing_fanned_out(engine, run_id, ctx):
    """No item, no preview job, the run still owned by its rank job and never ranked."""
    run_ = run_row(engine, run_id)
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []
    assert (run_["state"], run_["stage"], run_["current_job_id"]) == ("RUNNING", "FINDING_MOMENTS", ctx.lease.job_id)
    assert (run_["ranking_used"], run_["checkpoint"], run_["outcome_code"]) == (None, None, None)


def take_over(env, ctx):
    """A newer attempt holds the job: the stale worker's lease is handed back and leased by another worker."""
    settings, engine, _ = env
    queue = JobQueue(engine)
    queue.release_owned_by(ctx.lease.worker_uuid, reason="test: the worker stalled")
    newer = queue.lease("N" * 26, ResourceClass.CPU)
    assert newer is not None and newer.job_id == ctx.lease.job_id and newer.token != ctx.lease.token
    queue.start(newer)
    return JobContext(newer, settings, engine, "N" * 26, ctx.identity)


def set_run(engine, run_id, **values):
    with write_transaction(engine) as conn:
        conn.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(**values))


def set_artifact(engine, artifact_id, **values):
    with write_transaction(engine) as conn:
        conn.execute(update(Artifact.__table__).where(Artifact.id == artifact_id).values(**values))


def set_job(engine, job_id, state):
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == job_id).values(state=state))


def begin_with(monkeypatch, **values):
    """The stage sees these run values (ones the database CHECKs could never hold); everything else is real."""
    real = transition.begin

    def begin(*args, **kwargs):
        row = real(*args, **kwargs)
        return None if row is None else {**row, **values}
    monkeypatch.setattr(rk.transition, "begin", begin)


# -- registration and the boundary ---------------------------------------------------------------------------------

def test_the_stage_is_registered_and_fans_out_to_the_declared_stage():
    handlers = load_handlers()
    assert handlers["s1.rank"] is rk.rank_candidates
    assert stages.RANK.fan_out == "s1.preview" and stages.RANK.next_stage is None
    assert handlers["s1.preview"] is pv.preview                                  # the S1.4 boundary (S1.4-TESTS)
    assert transition.FANOUT_RUN_STAGES == ("PREPARING_PREVIEWS",)


# -- the exact expected pool and its items (S1.3-C-POOL-INPUT, S1.3-C-ITEMS, S1.3-C-FANOUT) --------------------------

def test_the_expected_pool_becomes_k_content_items_and_one_preview_job_each(prepare_env):
    _settings, engine, account_id = prepare_env
    run_id, ctx, transcript = at_rank(prepare_env)
    pool_row, pool = the_pool(prepare_env, run_id)
    pool_bytes = file_of(prepare_env, pool_row).read_bytes()
    out = run(ctx)
    items, previews = items_of(engine, run_id), {j["id"]: j for j in previews_of(engine, run_id)}
    assert out == {"run_id": run_id, "candidate_pool": pool_row["id"], "k_requested": 5, "k_selected": 5,
                   "content_items": [i["id"] for i in items], "preview_jobs": [i["preview_job_id"] for i in items]}
    assert [i["rank"] for i in items] == [1, 2, 3, 4, 5]
    assert sorted(previews) == sorted(i["preview_job_id"] for i in items)      # exactly one job per item
    for item in items:
        job = previews[item["preview_job_id"]]
        assert job["idempotency_key"] == stages.PREVIEW.key(item["id"], 0) == f"s1p:{item['id']}:g0"
        assert job["payload"] == {"run_id": run_id, "account_id": account_id, "content_item_id": item["id"],
                                  "generation": 0}
        assert (job["state"], job["resource_class"], job["account_id"]) == ("QUEUED", "CPU", account_id)
        assert (item["account_id"], item["transcript_artifact_id"]) == (account_id, transcript["id"])
        assert (item["selection_source"], item["framing_policy"], item["caption_preset_ref"]) == \
            ("DETERMINISTIC", "FIT_BLUR", CAPTION)
        assert (item["review_state"], item["preview_state"], item["preview_generation"]) == ("NEW", "PENDING", 0)
        assert (item["suggestion_qa_state"], item["suggestion_qa_findings"]) == ("PENDING", [])
        assert item["suggestion_preview_artifact_id"] is None
        assert (item["rights_class_snapshot"], item["rights_version_snapshot"]) == ("OWN", 1)
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["stage"], run_["current_job_id"], run_["ranking_used"]) == \
        ("RUNNING", "PREPARING_PREVIEWS", None, "DETERMINISTIC")
    assert run_["outcome_code"] is None and run_["finished_at"] is None and "rank_s" in run_["stage_timings"]
    assert run_["checkpoint"] == {"rank": {
        "schema": 1, "rank_algo": "s1.rank/1", "select_algo": "s1.select/1", "pool_schema": 1,
        "config_sha256": pool["config_sha256"], "pool_artifact_id": pool_row["id"], "pool_sha256": pool_row["sha256"],
        "pool_identity": pool["pool_identity"], "transcript_artifact_id": transcript["id"],
        "transcript_sha256": transcript["sha256"], "k_requested": 5, "k_selected": 5,
        "candidate_ids": [i["pool_candidate_id"] for i in items], "job_id": ctx.lease.job_id,
        "attempt": ctx.lease.attempt, "generation": 0}}
    assert pools(engine, run_id) == [pool_row]                                    # S1.3-C: the pool is only read
    assert file_of(prepare_env, pool_row).read_bytes() == pool_bytes
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM ai_calls")).scalar_one() == 0  # no AI, no provider


def test_the_items_are_the_s1_3_a_ranking_of_the_committed_pool(prepare_env):
    """S1.3-C-RANK: exactly ``rank_pool(pool, K)``; label and reasons verbatim; order_value never contradicts rank."""
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env, doc=REORDERING)
    _row, pool = the_pool(prepare_env, run_id)
    run(ctx)
    items, picks = items_of(engine, run_id), rank_pool(pool, 5)
    assert [(i["rank"], i["pool_candidate_id"], i["source_start_us"], i["source_end_us"], i["order_value"])
            for i in items] == [(p.rank, p.candidate_id, p.start_us, p.end_us, float(p.adjusted_score)) for p in picks]
    by_id = {c["id"]: c for c in pool["candidates"]}
    for item, pick in zip(items, picks, strict=True):
        cand = by_id[item["pool_candidate_id"]]
        assert (item["label"], item["reasons"]) == (cand["label"], cand["reasons"])
        assert sum(r["points"] for r in item["reasons"]) == cand["score"] == pick.score
    values = [i["order_value"] for i in items]
    assert values == sorted(values, reverse=True)
    # The committed proximity penalty belongs to the S1.3-A sequence: here the picks differ from the raw order.
    assert [i["pool_candidate_id"] for i in items] != [c["id"] for c in pool["candidates"][:5]]


def test_the_same_inputs_give_the_same_logical_items_in_another_run(prepare_env):
    _settings, engine, _ = prepare_env
    first, _out, _ = fanned_out(prepare_env)
    second, _out, _ = fanned_out(prepare_env)
    assert logical(engine, first) == logical(engine, second) and len(logical(engine, first)) == 5
    assert not {i["id"] for i in items_of(engine, first)} & {i["id"] for i in items_of(engine, second)}


def test_the_items_take_the_run_s_rights_snapshot(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    set_run(engine, run_id, rights_class_snapshot="LICENSED", rights_version_snapshot=2)    # the source stays OWN / 1
    run(ctx)
    assert {(i["rights_class_snapshot"], i["rights_version_snapshot"]) for i in items_of(engine, run_id)} == \
        {("LICENSED", 2)}


@pytest.mark.parametrize("damage", [damage_removed, damage_flipped, damage_truncated], ids=lambda f: f.__name__)
def test_damaged_pool_bytes_send_the_run_back_to_select_which_repairs_them(prepare_env, damage):
    settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    old, _pool = the_pool(prepare_env, run_id)
    damage(file_of(prepare_env, old), old)
    out = run(ctx, rank=no_rank)
    run_ = run_row(engine, run_id)
    (select_job,) = [j for j in jobs_of(engine, run_id, "s1.select") if j["state"] == "QUEUED"]
    assert out == {"run_id": run_id, "redirected": select_job["id"], "reason": "CANDIDATE_POOL_MISSING",
                   "stage": "s1.select"}
    assert (run_["retry_generation"], run_["current_job_id"], run_["stage"]) == (1, select_job["id"], "FINDING_MOMENTS")
    assert select_job["idempotency_key"] == stages.SELECT.key(run_id, 1)
    assert run_["config_snapshot"]["asr"]["history"][-1]["reason"] == "CANDIDATE_POOL_MISSING"
    assert pools(engine, run_id) == [old]                                         # rank neither rebuilds nor demotes
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []
    JobQueue(engine).complete(ctx.lease, out)
    ctx_s = leased_ctx(settings, engine)
    repaired = run_select(ctx_s)                                                  # s1.select repairs it, byte for byte
    JobQueue(engine).complete(ctx_s.lease, repaired)
    (new,) = pools(engine, run_id)
    assert repaired["repaired"] is True and (new["sha256"], new["producer_key"]) == (old["sha256"], old["producer_key"])
    ctx_r = leased_ctx(settings, engine)
    assert JobQueue(engine).get(ctx_r.lease.job_id)["idempotency_key"] == stages.RANK.key(run_id, 1)
    assert run(ctx_r)["k_selected"] == 5
    assert run_row(engine, run_id)["checkpoint"]["rank"]["pool_artifact_id"] == new["id"]


def mismatched(env, run_id, how):
    """Intact bytes (the row's sha256 and size made to match) that are not exactly this run's pool."""
    settings, engine, _ = env
    row, pool = the_pool(env, run_id)
    if how == "a producer identity of another pool":
        set_artifact(engine, row["id"], producer={**row["producer"], "pool_identity": "0" * 64})
        return
    data = {
        "not JSON": lambda: b"not a pool at all",
        "not canonical": lambda: json.dumps(pool, indent=1).encode(),
        "another configuration": lambda: dumps_pool(build_pool(
            view_of(DOC, transcript_sha256=pool["inputs"]["transcript_sha256"]), config_with(weights={"pace": 81}))),
        "another transcript": lambda: dumps_pool(build_pool(view_of(DOC, transcript_sha256="b" * 64),
                                                            selection_config(settings.configs_dir))),
    }[how]()
    file_of(env, row).write_bytes(data)
    set_artifact(engine, row["id"], sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data))


MISMATCHES = ["not JSON", "not canonical", "another configuration", "another transcript",
              "a producer identity of another pool"]


@pytest.mark.parametrize("how", MISMATCHES)
def test_intact_bytes_that_are_not_this_pool_are_a_permanent_mismatch(prepare_env, how):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    mismatched(prepare_env, run_id, how)
    (row,) = pools(engine, run_id)
    out = run(ctx, rank=no_rank)
    assert out == {"run_id": run_id, "outcome": "CANDIDATE_POOL_MISMATCH", "committed": True}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"], run_["retry_generation"]) == ("FAILED", "CANDIDATE_POOL_MISMATCH", 0)
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == [] and pools(engine, run_id) == [row]


def test_a_pool_under_another_key_is_never_read_and_select_then_stops(prepare_env):
    settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    row, _pool = the_pool(prepare_env, run_id)
    set_artifact(engine, row["id"], producer_key="f" * 64)
    out = run(ctx, rank=no_rank)
    assert out["reason"] == "CANDIDATE_POOL_MISSING" and items_of(engine, run_id) == []
    JobQueue(engine).complete(ctx.lease, out)
    ctx_s = leased_ctx(settings, engine)
    assert run_select(ctx_s)["outcome"] == "CANDIDATE_POOL_MISMATCH"             # one pool per run (S1.3-B-REUSE)
    assert [p["id"] for p in pools(engine, run_id)] == [row["id"]] and previews_of(engine, run_id) == []


def test_the_pool_of_another_run_is_never_read(prepare_env):
    _settings, engine, _ = prepare_env
    other_id, _other_ctx, _ = at_rank(prepare_env)                                # the same inputs: the same key
    run_id, ctx, _ = at_rank(prepare_env)
    (mine,), (theirs,) = pools(engine, run_id), pools(engine, other_id)
    assert mine["producer_key"] == theirs["producer_key"]
    set_artifact(engine, mine["id"], state="FAILED")
    out = run(ctx, rank=no_rank)
    assert out["reason"] == "CANDIDATE_POOL_MISSING" and items_of(engine, run_id) == []
    assert pools(engine, other_id) == [theirs]


def test_a_missing_expected_transcript_sends_the_run_back_to_select(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_rank(prepare_env)
    set_artifact(engine, transcript["id"], state="FAILED")
    out = run(ctx, rank=no_rank)
    assert out["reason"] == "CANDIDATE_POOL_MISSING" and run_row(engine, run_id)["retry_generation"] == 1
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []


def test_the_redirect_limit_ends_the_run(prepare_env):
    settings, engine, _ = prepare_env
    limit = asr_config(settings.configs_dir).limits.max_redirects_per_run
    pin = dict(CPU_PIN, history=[{"seq": i + 1, "kind": "STAGE_REDIRECT"} for i in range(limit)])
    run_id, ctx, _ = at_rank(prepare_env, snap=snapshot(selection_config(settings.configs_dir), asr=pin))
    row, _pool = the_pool(prepare_env, run_id)
    damage_flipped(file_of(prepare_env, row), row)
    assert run(ctx, rank=no_rank) == {"run_id": run_id, "outcome": "REDIRECT_LIMIT", "committed": True}
    assert run_row(engine, run_id)["outcome_code"] == "REDIRECT_LIMIT" and items_of(engine, run_id) == []


def test_an_unreadable_pool_is_transient_and_the_retry_fans_out_once(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)

    def unreadable(*_args, **_kwargs):
        raise PermissionError("the indexer holds the file")
    monkeypatch.setattr(rk.artifacts, "file_ok", unreadable)
    with pytest.raises(TransientJobError) as raised:
        run(ctx, rank=no_rank)
    monkeypatch.undo()
    assert classify(raised.value) is ErrorClass.TRANSIENT
    nothing_fanned_out(engine, run_id, ctx)
    assert run(ctx)["k_selected"] == 5                                            # the retry, before any item existed
    assert len(items_of(engine, run_id)) == 5 and len(previews_of(engine, run_id)) == 5


def test_the_stage_never_reads_the_selection_file(prepare_env, tmp_path, monkeypatch):
    settings, engine, account_id = prepare_env
    configs = tmp_path / "configs"
    shutil.copytree(settings.configs_dir, configs)
    local = settings.model_copy(update={"configs_dir": configs})
    run_id, ctx, _ = at_rank((local, engine, account_id), cfg=selection_config(configs))
    (configs / "selection.toml").unlink()

    def refuse(*_args, **_kwargs):
        raise AssertionError("a created run must not read configs/selection.toml")
    monkeypatch.setattr(selection_config_module, "load_selection_config", refuse)
    monkeypatch.setattr(selection_config_module.tomllib, "load", refuse)
    assert run(ctx)["k_selected"] == 5 and len(items_of(engine, run_id)) == 5


# -- K (S1.3-C-K) -------------------------------------------------------------------------------------------------

def test_k_is_the_run_s_requested_candidates_and_cuts_one_sequence(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    chosen = {}
    for k in (5, 4, 3):                                                           # the values the DB CHECK allows
        run_id, ctx, _ = at_rank(prepare_env)
        set_run(engine, run_id, requested_candidates=k)
        out = run(ctx)
        assert (out["k_requested"], out["k_selected"]) == (k, k)
        assert run_row(engine, run_id)["checkpoint"]["rank"]["k_requested"] == k
        chosen[k] = logical(engine, run_id)
    for k in (2, 1):                                     # valid for the stage (1..5), not storable: given at begin
        run_id, ctx, _ = at_rank(prepare_env)
        begin_with(monkeypatch, requested_candidates=k)
        assert run(ctx)["k_selected"] == k
        monkeypatch.undo()
        chosen[k] = logical(engine, run_id)
    assert all(chosen[k] == chosen[5][:k] for k in (1, 2, 3, 4))                  # the prefix property (S1.3-POOL-K)
    _row, pool = the_pool(prepare_env, run_id)
    assert all(rank_pool(pool, k) == rank_pool(pool, 5)[:k] for k in range(1, 6))


def test_fewer_picks_than_k_deliver_all_of_them(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env, doc=FEW)
    _row, pool = the_pool(prepare_env, run_id)
    out = run(ctx)
    assert len(pool["candidates"]) == len(rank_pool(pool, 5)) == 3
    assert (out["k_requested"], out["k_selected"]) == (5, 3)
    assert [i["rank"] for i in items_of(engine, run_id)] == [1, 2, 3] and len(previews_of(engine, run_id)) == 3
    run_ = run_row(engine, run_id)
    assert (run_["outcome_code"], run_["checkpoint"]["rank"]["k_selected"]) == (None, 3)   # no error code


@pytest.mark.parametrize("value", [0, 6, -1, True, False, 5.0, "5", None, [5]])
def test_requested_k_accepts_only_an_integer_in_1_to_5(value):
    with pytest.raises(sel.StageFailed) as raised:
        rk.requested_k({"requested_candidates": value})
    assert raised.value.code == "RUN_CONFIG_INVALID"


def test_requested_k_has_no_default():
    assert [rk.requested_k({"requested_candidates": k}) for k in range(1, 6)] == [1, 2, 3, 4, 5]
    with pytest.raises(sel.StageFailed):
        rk.requested_k({})


@pytest.mark.parametrize("value", [0, 6, "5", True, None])
def test_a_malformed_k_fails_the_run_before_the_pool_is_read(prepare_env, monkeypatch, value):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    begin_with(monkeypatch, requested_candidates=value)
    monkeypatch.setattr(rk, "loads_pool", no_rank)
    out = run(ctx, rank=no_rank)
    monkeypatch.undo()
    assert out == {"run_id": run_id, "outcome": "RUN_CONFIG_INVALID", "committed": True}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"]) == ("FAILED", "RUN_CONFIG_INVALID")
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []


def test_zero_picks_is_a_contract_violation_not_an_empty_success(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    out = run(ctx, rank=lambda pool, k: ())
    assert out == {"run_id": run_id, "outcome": "NO_ELIGIBLE_CANDIDATES", "committed": True}
    assert run_row(engine, run_id)["outcome_code"] == "NO_ELIGIBLE_CANDIDATES"
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []


# -- the frozen configuration (S1.3-C-CAPTION, S1.3-C-OUTCOMES) -----------------------------------------------------

BAD_CONFIGURATIONS = {
    "no caption preset": {"caption_preset_ref": None},
    "an empty caption preset": {"caption_preset_ref": ""},
    "a caption preset with a leading space": {"caption_preset_ref": " captions"},
    "a caption preset with a space": {"caption_preset_ref": "captions default"},
    "a caption preset longer than its column": {"caption_preset_ref": "c" * 65},
    "a caption preset with a line break": {"caption_preset_ref": "captions" + chr(10)},
    "a caption preset that is not ASCII": {"caption_preset_ref": chr(0x441) + "aptions"},
    "a caption preset that is a number": {"caption_preset_ref": 7},
    "a caption preset that is a list": {"caption_preset_ref": [CAPTION]},
    "no framing policy": {"framing_policy": None},
    "an unknown framing policy": {"framing_policy": "STRETCH"},
    "the paid ranking mode": {"ranking_mode": "AI"},
    "no ranking mode": {"ranking_mode": None},
    "no frozen selection block": {"selection": None},
    "an unknown ASR profile": {"asr": dict(CPU_PIN, profile="NO_SUCH_PROFILE")},
    "a language that is not a code": {"language": "english"},
}


@pytest.mark.parametrize("name", sorted(BAD_CONFIGURATIONS))
def test_an_invalid_frozen_configuration_is_run_config_invalid(prepare_env, name):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    edit = BAD_CONFIGURATIONS[name]
    snap = {**run_row(engine, run_id)["config_snapshot"], **edit}
    for key in [k for k, v in edit.items() if v is None]:
        del snap[key]                                                             # missing, not null
    set_run(engine, run_id, config_snapshot=snap)                                 # set at rank: earlier stages pass
    out = run(ctx, rank=no_rank)
    assert out == {"run_id": run_id, "outcome": "RUN_CONFIG_INVALID", "committed": True}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"], run_["ranking_used"]) == ("FAILED", "RUN_CONFIG_INVALID", None)
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []


def test_the_frozen_caption_preset_and_framing_policy_are_copied_verbatim(prepare_env):
    settings, engine, _ = prepare_env
    for ref, framing in (("Brand.Kit:v2/bold@3-x_y", "CENTER"), ("c" * 64, "FIT_BLUR")):
        run_id, ctx, _ = at_rank(prepare_env, snap=snapshot(selection_config(settings.configs_dir),
                                                            caption_preset_ref=ref, framing_policy=framing))
        run(ctx)
        assert {(i["caption_preset_ref"], i["framing_policy"]) for i in items_of(engine, run_id)} == {(ref, framing)}


def test_a_job_naming_another_account_is_refused(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    ctx.lease.payload["account_id"] = "X" * 26
    assert run(ctx, rank=no_rank)["outcome"] == "RUN_CONFIG_INVALID" and items_of(engine, run_id) == []


def test_a_missing_source_is_source_missing(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    set_artifact(engine, run_row(engine, run_id)["source_artifact_id"], state="FAILED")
    assert run(ctx, rank=no_rank)["outcome"] == "SOURCE_MISSING" and items_of(engine, run_id) == []


# -- idempotency and the unique identity --------------------------------------------------------------------------

def test_a_retry_after_the_fan_out_changes_nothing(prepare_env):
    """The same attempt again (the runner died before completing), then the reclaimed job leased again."""
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    run(ctx)
    before = (items_of(engine, run_id), previews_of(engine, run_id), run_row(engine, run_id))
    assert run(ctx) == {"skipped": "this attempt does not own the run"}
    assert run(take_over(prepare_env, ctx)) == {"skipped": "this attempt does not own the run"}
    assert (items_of(engine, run_id), previews_of(engine, run_id), run_row(engine, run_id)) == before


def test_a_run_with_items_cannot_be_restarted(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, _out, _ = fanned_out(prepare_env)
    before = (run_row(engine, run_id), len(jobs_of(engine, run_id)))
    with write_transaction(engine) as conn:
        run_ = conn.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one()
        for target in (stages.PREPARE, stages.SELECT, stages.RANK):
            with pytest.raises(transition.ItemsExist):
                transition.restart_stage_in(conn, run=run_, target=target, from_stage="s1.preview",
                                            reason="TEST_RETRY", job_id=None, new_state="QUEUED")
    assert (run_row(engine, run_id), len(jobs_of(engine, run_id))) == before


def test_the_database_refuses_a_second_item_at_a_rank(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, _out, _ = fanned_out(prepare_env)
    second = {**items_of(engine, run_id)[0], "id": new_ulid(), "pool_candidate_id": "f" * 32}     # rank 1 again
    with pytest.raises(IntegrityError, match="UNIQUE"), write_transaction(engine) as conn:
        conn.execute(ContentItem.__table__.insert().values(**second))
    assert len(items_of(engine, run_id)) == 5


def an_item(run_, transcript_id):
    now = utcnow()
    return {"id": new_ulid(), "account_id": run_["account_id"], "pipeline_run_id": run_["id"], "rank": 1,
            "pool_candidate_id": "e" * 32, "source_start_us": 0, "source_end_us": 1,
            "transcript_artifact_id": transcript_id, "label": "l", "reasons": [], "order_value": 0.0,
            "selection_source": "DETERMINISTIC", "framing_policy": "FIT_BLUR", "caption_preset_ref": CAPTION,
            "review_state": "NEW", "preview_state": "PENDING", "preview_generation": 0,
            "suggestion_qa_state": "PENDING", "suggestion_qa_findings": [], "rights_class_snapshot": "OWN",
            "rights_version_snapshot": 1, "created_at": now, "updated_at": now, "version": 1}


@pytest.mark.parametrize("earlier", ["an item", "a recorded ranking", "a rank checkpoint"])
def test_the_fan_out_refuses_a_run_that_already_ranked(prepare_env, earlier):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_rank(prepare_env)
    if earlier == "an item":
        with write_transaction(engine) as conn:
            conn.execute(ContentItem.__table__.insert().values(**an_item(run_row(engine, run_id), transcript["id"])))
    else:
        set_run(engine, run_id, **({"ranking_used": "DETERMINISTIC"} if earlier == "a recorded ranking"
                                   else {"checkpoint": {"rank": {}}}))
    def state():
        run_ = run_row(engine, run_id)
        return (items_of(engine, run_id), previews_of(engine, run_id), run_["stage"], run_["current_job_id"],
                run_["ranking_used"], run_["checkpoint"])
    before = state()
    with pytest.raises(transition.ItemsExist):
        run(ctx)
    assert state() == before


def seeds_at_rank(env, **kw):
    """A run owned by its rank job, and the seeds the stage would hand to the fan-out."""
    run_id, ctx, transcript = at_rank(env, **kw)
    _row, pool = the_pool(env, run_id)
    seeds = rk.item_seeds(rank_pool(pool, 5), pool, transcript["id"], rk.FrozenItems("FIT_BLUR", CAPTION))
    return run_id, ctx, seeds


def fan_out(engine, ctx, seeds, definition=stages.RANK, ranking="DETERMINISTIC"):
    return transition.fan_out(engine, run_id=ctx.payload["run_id"], job_id=ctx.lease.job_id, token=ctx.lease.token,
                              definition=definition, items=seeds, ranking=ranking, provenance={})


BAD_SEEDS = {
    "no item": (lambda s: [], "at least one item"),
    "ranks that do not start at 1": (lambda s: s[1:], "1..n"),
    "a rank set twice": (lambda s: s + s[:1], "1..n"),
    "a candidate twice": (lambda s: [s[0], {**s[1], "pool_candidate_id": s[0]["pool_candidate_id"]}], "distinct"),
    "an empty span": (lambda s: [{**s[0], "source_end_us": s[0]["source_start_us"]}], "SOURCE span"),
    "another selection source": (lambda s: [{**s[0], "selection_source": "AI"}], "ranking"),
    "a lifecycle field": (lambda s: [{**s[0], "preview_state": "READY"}], "fields"),
}


@pytest.mark.parametrize("name", sorted(BAD_SEEDS))
def test_the_fan_out_refuses_bad_seeds_and_writes_nothing(prepare_env, name):
    _settings, engine, _ = prepare_env
    run_id, ctx, seeds = seeds_at_rank(prepare_env)
    edit, match = BAD_SEEDS[name]
    with pytest.raises(ValueError, match=match):
        fan_out(engine, ctx, edit(seeds))
    nothing_fanned_out(engine, run_id, ctx)


def test_the_fan_out_refuses_more_items_than_requested_another_stage_and_another_ranking(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, seeds = seeds_at_rank(prepare_env)
    set_run(engine, run_id, requested_candidates=3)
    with pytest.raises(ValueError, match="asked for 3"):
        fan_out(engine, ctx, seeds)
    with pytest.raises(ValueError, match="no fan-out stage"):
        fan_out(engine, ctx, seeds, definition=stages.SELECT)
    with pytest.raises(ValueError, match="unknown ranking"):
        fan_out(engine, ctx, seeds, ranking="RANDOM")
    nothing_fanned_out(engine, run_id, ctx)


def test_an_existing_child_key_is_a_conflict_and_rolls_everything_back(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    clash = new_ulid()
    with write_transaction(engine) as conn:                                       # a job already holds the key
        enqueue_in(conn, JobSpec(stage="s1.preview", resource_class=ResourceClass.CPU, payload={},
                                 idempotency_key=stages.PREVIEW.key(clash, 0)))
    ids = iter([clash] + [new_ulid() for _ in range(4)])
    monkeypatch.setattr(transition, "new_ulid", lambda: next(ids))
    with pytest.raises(transition.StageConflict):
        run(ctx)
    nothing_fanned_out(engine, run_id, ctx)


# -- one transaction: injected failures roll all of it back (S1.3-C-FANOUT) -----------------------------------------

def inject(engine, trigger):
    with write_transaction(engine) as conn:
        conn.exec_driver_sql(f"CREATE TRIGGER inject_fault {trigger}")


def clear(engine):
    with write_transaction(engine) as conn:
        conn.exec_driver_sql("DROP TRIGGER inject_fault")


ABORT = "BEGIN SELECT RAISE(ABORT, 'injected fault'); END"
FAULTS = {
    "after the first item": "BEFORE INSERT ON content_items WHEN (SELECT count(*) FROM content_items "
                            f"WHERE pipeline_run_id = NEW.pipeline_run_id) >= 1 {ABORT}",
    "after all items, before the first job": f"BEFORE INSERT ON jobs WHEN NEW.stage = 's1.preview' {ABORT}",
    "during the job creation": "BEFORE INSERT ON jobs WHEN NEW.stage = 's1.preview' AND (SELECT count(*) FROM jobs "
                               f"WHERE stage = 's1.preview' AND pipeline_id = NEW.pipeline_id) >= 2 {ABORT}",
    "while an item takes its job": f"BEFORE UPDATE OF preview_job_id ON content_items WHEN NEW.rank = 3 {ABORT}",
    "before the run moves": "BEFORE UPDATE OF stage ON pipeline_runs WHEN NEW.stage = 'PREPARING_PREVIEWS' "
                            f"{ABORT}",
}


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_a_failure_inside_the_fan_out_rolls_all_of_it_back_and_a_retry_completes_once(prepare_env, fault):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    inject(engine, FAULTS[fault])
    with pytest.raises(IntegrityError, match="injected fault"):
        run(ctx)
    nothing_fanned_out(engine, run_id, ctx)
    clear(engine)
    assert run(ctx)["k_selected"] == 5                                            # the retry, by the same lease
    assert len(items_of(engine, run_id)) == 5 and len(previews_of(engine, run_id)) == 5


def test_a_permanent_failure_in_the_fan_out_closes_the_run_never_strands_it(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    inject(engine, FAULTS["during the job creation"])
    with pytest.raises(IntegrityError) as raised:
        run(ctx)
    assert JobQueue(engine).fail(ctx.lease, raised.value) is JobState.FAILED      # PERMANENT, as the runner records it
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_FAILED")]
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []


def test_a_busy_database_is_transient_and_the_retry_fans_out_once(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    real, calls = transition.enqueue_in, []

    def busy_at_the_second_job(conn, spec, **kw):
        calls.append(spec.idempotency_key)
        if len(calls) == 2:
            raise OperationalError("INSERT INTO jobs ...", {}, sqlite3.OperationalError("database is locked"))
        return real(conn, spec, **kw)
    monkeypatch.setattr(transition, "enqueue_in", busy_at_the_second_job)
    with pytest.raises(OperationalError) as raised:
        run(ctx)
    assert classify(raised.value) is ErrorClass.TRANSIENT
    nothing_fanned_out(engine, run_id, ctx)
    assert run(ctx)["k_selected"] == 5 and len(previews_of(engine, run_id)) == 5


@pytest.mark.parametrize("change", ["the pool file", "the pool row", "the TRANSCRIPT row"])
def test_an_input_that_changes_before_the_commit_rolls_back_as_transient(prepare_env, change):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_rank(prepare_env)
    row, _pool = the_pool(prepare_env, run_id)

    def rank_then_change(pool, k):
        if change == "the pool file":
            file_of(prepare_env, row).unlink()
        else:
            set_artifact(engine, row["id"] if change == "the pool row" else transcript["id"], state="FAILED")
        return rank_pool(pool, k)
    with pytest.raises(TransientJobError, match="changed before the commit"):
        run(ctx, rank=rank_then_change)
    nothing_fanned_out(engine, run_id, ctx)


def test_the_items_are_invisible_until_the_commit_and_a_reclaim_waits_for_it(prepare_env, monkeypatch):
    """BEGIN IMMEDIATE: a reclaim of the lease during the fan-out waits for the commit; the reclaimed job then cannot
    begin, so there is never a second set of items or jobs."""
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    real, seen = transition.enqueue_in, {}

    def enqueue_while_a_reclaim_waits(conn, spec, **kw):
        if "thread" not in seen:
            seen["visible"] = items_of(engine, run_id)                            # another connection, mid-transaction

            def reclaim():
                seen["reclaimed"] = JobQueue(engine).release_owned_by(ctx.lease.worker_uuid, reason="test: stalled")
            seen["thread"] = threading.Thread(target=reclaim)
            seen["thread"].start()
            seen["thread"].join(timeout=0.5)
            seen["waited"] = seen["thread"].is_alive()
        return real(conn, spec, **kw)
    monkeypatch.setattr(transition, "enqueue_in", enqueue_while_a_reclaim_waits)
    out = run(ctx)
    seen["thread"].join(timeout=10)
    monkeypatch.undo()
    assert seen["visible"] == [] and seen["waited"] is True and seen["reclaimed"] == [ctx.lease.job_id]
    assert out["k_selected"] == 5
    queue = JobQueue(engine)
    again = queue.lease("N" * 26, ResourceClass.CPU)
    assert again is not None and again.job_id == ctx.lease.job_id
    queue.start(again)
    assert run(JobContext(again, ctx.settings, engine, "N" * 26, ctx.identity)) == \
        {"skipped": "this attempt does not own the run"}
    assert len(items_of(engine, run_id)) == 5 and len(previews_of(engine, run_id)) == 5


# -- fencing ------------------------------------------------------------------------------------------------------

def test_a_stale_worker_cannot_create_items_or_jobs(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    newer = {}

    def rank_then_lose_the_fence(pool, k):
        newer["ctx"] = take_over(prepare_env, ctx)
        return rank_pool(pool, k)
    assert run(ctx, rank=rank_then_lose_the_fence) == {"skipped": "the fence was lost before the commit"}
    nothing_fanned_out(engine, run_id, ctx)                                       # the job is the same, its lease newer
    assert run(newer["ctx"])["k_selected"] == 5                                   # the newer attempt fans out once
    assert run(ctx) == {"skipped": "this attempt does not own the run"}
    assert len(items_of(engine, run_id)) == 5 and len(previews_of(engine, run_id)) == 5


def test_a_stale_worker_cannot_fail_the_run(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    mismatched(prepare_env, run_id, "a producer identity of another pool")
    newer = {}

    def lose_the_fence():                                                         # at the check before the pool is read
        if "ctx" not in newer:
            newer["ctx"] = take_over(prepare_env, ctx)
    ctx.check_cancelled = lose_the_fence
    out = run(ctx, rank=no_rank)
    assert out == {"run_id": run_id, "outcome": "CANDIDATE_POOL_MISMATCH", "committed": False}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"], run_["current_job_id"]) == ("RUNNING", None, ctx.lease.job_id)


def test_a_stale_worker_cannot_redirect_the_run(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    row, _pool = the_pool(prepare_env, run_id)
    damage_flipped(file_of(prepare_env, row), row)
    newer = {}

    def lose_the_fence():
        if "ctx" not in newer:
            newer["ctx"] = take_over(prepare_env, ctx)
    ctx.check_cancelled = lose_the_fence
    assert run(ctx, rank=no_rank) == {"skipped": "the fence was lost before the redirect"}
    assert run_row(engine, run_id)["retry_generation"] == 0
    assert [j for j in jobs_of(engine, run_id, "s1.select") if j["state"] == "QUEUED"] == []


# -- cancellation (S1.3-C-OUTCOMES) ---------------------------------------------------------------------------------

def test_a_cancelled_job_never_reads_the_pool(prepare_env, monkeypatch):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    ctx.cancel.set()                                                              # what the heartbeat does on LeaseLost
    monkeypatch.setattr(rk, "loads_pool", no_rank)
    with pytest.raises(JobCancelled):
        run(ctx, rank=no_rank)
    nothing_fanned_out(engine, run_id, ctx)


@pytest.mark.parametrize("why", ["a redirect", "a fenced FAILED"])
def test_a_cancelled_attempt_neither_redirects_nor_fails_the_run(prepare_env, why):
    _settings, engine, _ = prepare_env
    run_id, ctx, transcript = at_rank(prepare_env)
    if why == "a redirect":
        set_artifact(engine, transcript["id"], state="FAILED")                    # the next step would be a redirect
    else:
        snap = {**run_row(engine, run_id)["config_snapshot"], "framing_policy": "STRETCH"}
        set_run(engine, run_id, config_snapshot=snap)                             # ... or RUN_CONFIG_INVALID
    ctx.cancel.set()
    with pytest.raises(JobCancelled):
        run(ctx, rank=no_rank)
    nothing_fanned_out(engine, run_id, ctx)
    assert run_row(engine, run_id)["retry_generation"] == 0
    assert [j for j in jobs_of(engine, run_id, "s1.select") if j["state"] == "QUEUED"] == []


def test_a_cancel_after_the_ranking_creates_nothing(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)

    def rank_then_cancel(pool, k):
        picks = rank_pool(pool, k)
        ctx.cancel.set()
        return picks
    with pytest.raises(JobCancelled):
        run(ctx, rank=rank_then_cancel)
    nothing_fanned_out(engine, run_id, ctx)


def test_a_job_cancelled_in_the_database_before_the_commit_creates_nothing(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)

    def rank_while_cancelled(pool, k):
        JobQueue(engine).cancel(ctx.lease.job_id, reason="a person cancelled the run")
        return rank_pool(pool, k)
    assert run(ctx, rank=rank_while_cancelled) == {"skipped": "the fence was lost before the commit"}
    assert items_of(engine, run_id) == [] and previews_of(engine, run_id) == []
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_CANCELLED")]


def test_a_cancel_after_the_commit_leaves_the_run_to_its_items(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    out = run(ctx)
    queue = JobQueue(engine)
    assert queue.cancel(ctx.lease.job_id, reason="cancelled after the commit")
    with pytest.raises(LeaseLost):
        queue.complete(ctx.lease, out)                                            # what the runner then meets
    assert transition.reconcile_serial(engine) == []
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["stage"]) == ("RUNNING", "PREPARING_PREVIEWS") and len(items_of(engine, run_id)) == 5
    assert {j["state"] for j in previews_of(engine, run_id)} == {"QUEUED"}


# -- reconcile_fanout (S1.3-C-RECONCILE) ----------------------------------------------------------------------------

def lease_preview(engine):
    queue = JobQueue(engine)
    lease = queue.lease("P" * 26, ResourceClass.CPU)
    assert lease is not None and lease.stage == "s1.preview"
    queue.start(lease)
    return lease


def test_items_whose_job_died_fail_and_then_the_run_once(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, _out, _ = fanned_out(prepare_env)
    items, queue = items_of(engine, run_id), JobQueue(engine)
    checkpoint = run_row(engine, run_id)["checkpoint"]
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}       # every child alive
    queue.fail(lease_preview(engine), PermanentJobError("no handler for stage 's1.preview'"))   # what happens today
    assert transition.reconcile_fanout(engine) == {"items": [items[0]["id"]], "runs": [], "fanned_in": []}
    assert run_row(engine, run_id)["state"] == "RUNNING"
    queue.cancel(items[1]["preview_job_id"])
    set_job(engine, items[2]["preview_job_id"], "DEAD_LETTER")
    set_job(engine, items[3]["preview_job_id"], "COMPLETED")                      # finished without moving its item
    assert transition.reconcile_fanout(engine) == {"items": [i["id"] for i in items[1:4]], "runs": [], "fanned_in": []}
    queue.fail(lease_preview(engine), PermanentJobError("no handler for stage 's1.preview'"))
    assert transition.reconcile_fanout(engine) == {"items": [items[4]["id"]], "runs": [(run_id, "PREVIEWS_FAILED")], "fanned_in": []}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"], run_["stage"]) == ("FAILED", "PREVIEWS_FAILED", "PREPARING_PREVIEWS")
    assert run_["finished_at"] is not None and run_["checkpoint"] == checkpoint
    assert {i["preview_state"] for i in items_of(engine, run_id)} == {"FAILED"}
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}       # never finished twice
    assert run_row(engine, run_id) == run_


def test_a_run_whose_every_item_job_was_cancelled_is_stage_cancelled(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, _out, _ = fanned_out(prepare_env)
    for item in items_of(engine, run_id):
        JobQueue(engine).cancel(item["preview_job_id"], reason="the acceptance run stops at the fan-out")
    assert transition.reconcile_fanout(engine)["runs"] == [(run_id, "STAGE_CANCELLED")]
    assert run_row(engine, run_id)["outcome_code"] == "STAGE_CANCELLED"


def test_only_the_item_s_current_job_counts(prepare_env):
    _settings, engine, account_id = prepare_env
    run_id, _out, _ = fanned_out(prepare_env)
    item = items_of(engine, run_id)[0]
    JobQueue(engine).cancel(item["preview_job_id"])                               # the old job is dead, but the item
    with write_transaction(engine) as conn:                                       # moved on (a later per-item retry)
        newer = enqueue_in(conn, JobSpec(stage="s1.preview", resource_class=ResourceClass.CPU, payload={},
                                         idempotency_key=stages.PREVIEW.key(item["id"], 1), pipeline_id=run_id,
                                         account_id=account_id))
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == item["id"])
                     .values(preview_job_id=newer.job_id, preview_generation=1))
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}


def test_reconciliation_never_makes_an_item_ready_or_a_run_completed(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, _out, _ = fanned_out(prepare_env)
    items = items_of(engine, run_id)
    with write_transaction(engine) as conn:                                       # as the S1.4 handler will: READY
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == items[0]["id"])
                     .values(preview_state="READY"))
    set_job(engine, items[0]["preview_job_id"], "COMPLETED")
    for item in items[1:]:
        JobQueue(engine).cancel(item["preview_job_id"])
    assert transition.reconcile_fanout(engine) == {"items": [i["id"] for i in items[1:]], "runs": [],
                                                   "fanned_in": [run_id]}         # S1.4-FANIN: the S1.5 boundary
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"], run_["stage"]) == ("RUNNING", None, "QUALITY_CHECKS")
    assert [i["preview_state"] for i in items_of(engine, run_id)] == ["READY", "FAILED", "FAILED", "FAILED", "FAILED"]


def test_the_two_reconcilers_never_touch_each_other_s_runs(prepare_env):
    _settings, engine, _ = prepare_env
    fanned_id, _out, _ = fanned_out(prepare_env)
    run_id, ctx, _ = at_rank(prepare_env)                     # its harness cancelled the QUEUED preview jobs above
    JobQueue(engine).cancel(ctx.lease.job_id, reason="test")
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_CANCELLED")]
    assert transition.reconcile_fanout(engine) == {"items": [i["id"] for i in items_of(engine, fanned_id)],
                                                   "runs": [(fanned_id, "STAGE_CANCELLED")], "fanned_in": []}


def test_the_real_worker_ranks_and_today_s_boundary_ends_previews_failed(prepare_env):
    """With the registered handlers: s1.rank fans out, every s1.preview job fails (the harness source is not media, so
    it has no media_info: PREVIEW_INPUT_INVALID, S1.4-TESTS) and the maintenance tick closes the run PREVIEWS_FAILED: a
    terminal outcome, never a stranded or a fake success."""
    settings, engine, _ = prepare_env
    run_id, ctx_s, _ = at_select(prepare_env, snap=snapshot(selection_config(settings.configs_dir)))
    out = run_select(ctx_s)
    JobQueue(engine).complete(ctx_s.lease, out)
    Worker(settings, engine, ResourceClass.CPU, idle_exit_s=0.5).run()
    rank_job = JobQueue(engine).get(out["next_job_id"])
    assert rank_job["state"] == "COMPLETED" and rank_job["result"]["k_selected"] == 5
    previews = previews_of(engine, run_id)
    assert len(previews) == 5 and all(j["state"] == "FAILED" and j["last_error"].startswith("PermanentJobError: PREVIEW_INPUT_INVALID:")
                                      for j in previews)
    result = maintenance.run_once(settings, engine)
    assert result["fan_out_runs"]["runs"] == [(run_id, "PREVIEWS_FAILED")]
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"]) == ("FAILED", "PREVIEWS_FAILED")
    assert {i["preview_state"] for i in items_of(engine, run_id)} == {"FAILED"}


# -- the rank provenance in the checkpoint (S1.3-RANK-PROVENANCE) ---------------------------------------------------

def test_the_rank_provenance_is_additive_and_kept_by_later_moves(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    set_run(engine, run_id, checkpoint={"other": {"kept": True}})
    run(ctx)
    checkpoint = run_row(engine, run_id)["checkpoint"]
    assert set(checkpoint) == {"other", "rank"} and checkpoint["other"] == {"kept": True}
    for item in items_of(engine, run_id):
        JobQueue(engine).cancel(item["preview_job_id"])
    assert transition.reconcile_fanout(engine)["runs"] == [(run_id, "STAGE_CANCELLED")]
    assert run_row(engine, run_id)["checkpoint"] == checkpoint


def test_a_redirect_keeps_the_checkpoint(prepare_env):
    _settings, engine, _ = prepare_env
    run_id, ctx, _ = at_rank(prepare_env)
    set_run(engine, run_id, checkpoint={"other": 1})
    row, _pool = the_pool(prepare_env, run_id)
    damage_removed(file_of(prepare_env, row), row)
    assert run(ctx, rank=no_rank)["reason"] == "CANDIDATE_POOL_MISSING"
    assert run_row(engine, run_id)["checkpoint"] == {"other": 1}


def test_only_the_fan_out_writes_the_checkpoint():
    moves = (transition.begin, transition.advance, transition.fail, transition.redirect, transition.restart_stage_in,
             transition.reconcile_serial, transition.reconcile_fanout)
    assert all("checkpoint" not in inspect.getsource(move) for move in moves)
    assert "checkpoint" in inspect.getsource(transition.fan_out)
