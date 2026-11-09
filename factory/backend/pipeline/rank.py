"""s1.rank: CANDIDATE_POOL -> ContentItems, one s1.preview job each (S1 plan §5.2, G1, G2, G4; DECISIONS S1.3-C-*).

One attempt, in this order; no database transaction is open while the pool is read and ranked:

1. Fenced begin (§5.2 step 1). The job must name the run's account, and the run's frozen configuration must hold a valid
   selection block (S1.3-B-SNAPSHOT), K = ``requested_candidates`` in 1..5 (S1.3-C-K), ``ranking_mode`` DETERMINISTIC, a
   framing policy and a caption preset reference (S1.3-C-CAPTION), and a valid ASR pin and language. Anything else is
   RUN_CONFIG_INVALID. The mutable ``configs/selection.toml`` is never read.
2. The input (S1.3-C-POOL-INPUT): the COMPLETE CANDIDATE_POOL row of this run under the EXPECTED key, recomputed from
   the frozen inputs with s1.select's own rules (never "the latest"). No such row (or no expected TRANSCRIPT), or bytes
   that fail G2: a fenced redirect to s1.select, which repairs the pool under S1.3-POOL-IMMUTABLE; rank never rebuilds,
   demotes or rewrites a pool. Intact bytes that are not exactly this pool: CANDIDATE_POOL_MISMATCH.
3. A cancellation check before the pool bytes are read, then the S1.3-A ranking ``selection.rank.rank_pool(pool, K)``,
   the only ranking there is (S1.3-C-RANK). Fewer picks than K: all of them (S1.3-C-K). Every other write (a redirect,
   a fenced FAILED) is also preceded by a cancellation check: a cancelled attempt writes nothing.
4. A cancellation check, then ONE fenced transaction (``transition.fan_out``, S1.3-C-FANOUT): the ContentItems, one
   s1.preview job per item, ``ranking_used``, the provenance in ``checkpoint["rank"]``, stage PREPARING_PREVIEWS and no
   current job, all or nothing. Its G4 check re-reads the pool and TRANSCRIPT rows and the pool file.

Outcomes (S1.3-C-OUTCOMES) are fenced ``transition.fail`` commits followed by a normal return. The stage calls no AI and
no provider, reserves no money, publishes nothing, writes no file, and reads and writes only its own account.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, select

from factory.backend.asr.frozen import FrozenAsrInvalid, for_run
from factory.backend.asr import transcript as tr
from factory.backend.asr.backend import REDIRECT_LIMIT, RUN_CONFIG_INVALID
from factory.backend.asr.config import AsrConfig
from factory.backend.core.logging import get_logger
from factory.backend.database.models import Artifact
from factory.backend.jobs.retry import TransientJobError
from factory.backend.pipeline import artifacts, transition
from factory.backend.pipeline.select import (
    CANDIDATE_POOL_MISMATCH,
    NO_ELIGIBLE_CANDIDATES,
    POOL_CLASS,
    SOURCE_MISSING,
    SelectionSnapshotInvalid,
    StageFailed,
    frozen_selection,
    pool_matches,
    pool_producer_key,
    run_transcript_key,
)
from factory.backend.pipeline.stages import RANK, SELECT
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.selection.config import MAX_REQUESTED_CANDIDATES
from factory.backend.selection.pool import PoolInvalid, loads_pool
from factory.backend.selection.rank import InvalidK, Pick, rank_pool
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import register

log = get_logger(__name__)
_art = Artifact.__table__

CANDIDATE_POOL_MISSING = "CANDIDATE_POOL_MISSING"   # the redirect reason (G1), not a terminal outcome
RANKING = "DETERMINISTIC"
FRAMING_POLICIES = ("FIT_BLUR", "CENTER")             # the content_items CHECK (migration 0006)
CAPTION_PRESET_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,63}")   # fits content_items.caption_preset_ref
PROVENANCE_SCHEMA = 1


@dataclass(frozen=True)
class FrozenItems:
    """What every ContentItem of the run copies verbatim from its frozen configuration (S1.3-C-CAPTION)."""

    framing_policy: str
    caption_preset_ref: str


def requested_k(run: Mapping[str, Any]) -> int:
    """S1.3-C-K: the run's own K, an integer in 1..5; anything else is RUN_CONFIG_INVALID (there is no default)."""
    k = run.get("requested_candidates")
    if type(k) is not int or not 1 <= k <= MAX_REQUESTED_CANDIDATES:
        raise StageFailed(RUN_CONFIG_INVALID,
                          f"requested_candidates is not an integer in 1..{MAX_REQUESTED_CANDIDATES}")
    return k


def frozen_items(config_snapshot: Any) -> FrozenItems:
    """S1.3-C-CAPTION: deterministic ranking, a framing policy and a caption preset reference, frozen by the run's
    creator; RUN_CONFIG_INVALID otherwise. Only the reference's shape is checked: no preset registry exists yet."""
    snapshot = config_snapshot if isinstance(config_snapshot, dict) else {}
    if snapshot.get("ranking_mode") != RANKING:
        raise StageFailed(RUN_CONFIG_INVALID, "the run does not ask for deterministic ranking")
    framing = snapshot.get("framing_policy")
    if not (isinstance(framing, str) and framing in FRAMING_POLICIES):
        raise StageFailed(RUN_CONFIG_INVALID, "the run's framing policy is not FIT_BLUR or CENTER")
    caption = snapshot.get("caption_preset_ref")
    if not (isinstance(caption, str) and CAPTION_PRESET_RE.fullmatch(caption)):
        raise StageFailed(RUN_CONFIG_INVALID, "the run has no valid frozen caption preset reference")
    return FrozenItems(framing, caption)


def item_seeds(picks: tuple[Pick, ...], pool: Mapping[str, Any], transcript_id: str,
               frozen: FrozenItems) -> list[dict[str, Any]]:
    """S1.3-C-ITEMS: one ContentItem seed per pick; label and reasons are the pool candidate's, verbatim."""
    by_id = {cand["id"]: cand for cand in pool["candidates"]}
    return [{"rank": pick.rank, "pool_candidate_id": pick.candidate_id, "source_start_us": pick.start_us,
             "source_end_us": pick.end_us, "transcript_artifact_id": transcript_id,
             "label": by_id[pick.candidate_id]["label"], "reasons": by_id[pick.candidate_id]["reasons"],
             "order_value": float(pick.adjusted_score), "selection_source": RANKING,
             "framing_policy": frozen.framing_policy, "caption_preset_ref": frozen.caption_preset_ref}
            for pick in picks]


@dataclass(frozen=True)
class Deps:
    """What the stage runs on. Production uses the defaults; tests wrap the ranking or pass a clock."""

    rank: Callable[[Mapping[str, Any], int], tuple[Pick, ...]] = rank_pool
    clock: Callable[[], float] = time.monotonic


@register(RANK.job_stage)
def rank_candidates(ctx: JobContext) -> dict[str, Any]:
    return run_stage(ctx, Deps())


def run_stage(ctx: JobContext, deps: Deps) -> dict[str, Any]:
    run_id = ctx.payload.get("run_id")
    if not isinstance(run_id, str):
        return {"skipped": "no run in the payload"}
    run = transition.begin(ctx.engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                           definition=RANK)
    if run is None:
        return {"skipped": "this attempt does not own the run"}              # plan §5.2: return normally
    attempt = _Attempt(ctx, deps, run)
    try:
        return attempt.execute()
    except StageFailed as exc:
        return attempt.fail(exc.code)


class _Attempt:
    def __init__(self, ctx: JobContext, deps: Deps, run: dict[str, Any]) -> None:
        self.ctx, self.deps, self.run = ctx, deps, run
        self.engine = ctx.engine
        self.run_id, self.account_id = run["id"], run["account_id"]
        self.job_id, self.token = ctx.lease.job_id, ctx.lease.token
        self.paths = MediaPaths(ctx.settings.media_dir)
        self.started = deps.clock()

    def fail(self, code: str) -> dict[str, Any]:
        self.ctx.check_cancelled()                                      # a cancelled attempt writes nothing
        done = transition.fail(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token, code=code)
        log.info("rank.failed", run=self.run_id, job=self.job_id, code=code, committed=done)
        return {"run_id": self.run_id, "outcome": code, "committed": done}

    def execute(self) -> dict[str, Any]:
        if self.ctx.payload.get("account_id") != self.account_id:
            raise StageFailed(RUN_CONFIG_INVALID, "the job names another account")
        snapshot = self.run.get("config_snapshot")
        try:
            cfg = frozen_selection(snapshot)
        except SelectionSnapshotInvalid as exc:
            raise StageFailed(RUN_CONFIG_INVALID, str(exc)) from None
        k = requested_k(self.run)
        frozen = frozen_items(snapshot)
        try:
            asr = for_run(snapshot, self.ctx.settings.configs_dir)
        except FrozenAsrInvalid as exc:
            raise StageFailed(RUN_CONFIG_INVALID, str(exc)) from None
        transcript = self._own(tr.ARTIFACT_CLASS, run_transcript_key(snapshot, asr, self._source_sha256))
        if transcript is None:
            return self._back_to_select(asr, "no complete TRANSCRIPT under the expected key")
        row = self._own(POOL_CLASS, pool_producer_key(transcript_sha256=transcript["sha256"],
                                                      config_sha256=cfg.identity()))
        if row is None:
            return self._back_to_select(asr, "no complete CANDIDATE_POOL under the expected key")
        self.ctx.check_cancelled()                                      # S1.3-C-OUTCOMES: before the pool is read
        pool = self._pool(row, cfg.identity(), transcript)
        if pool is None:
            return self._back_to_select(asr, "the CANDIDATE_POOL bytes are not the committed ones")
        try:
            picks = self.deps.rank(pool, k)
        except InvalidK as exc:
            raise StageFailed(RUN_CONFIG_INVALID, str(exc)) from None
        if not picks:                                                   # a contract violation, never an empty success
            raise StageFailed(NO_ELIGIBLE_CANDIDATES, "the committed pool yields no clip")
        seeds = item_seeds(picks, pool, transcript["id"], frozen)
        self.ctx.check_cancelled()                                      # S1.3-C-OUTCOMES: before the fan-out commit
        return self._fan_out(seeds, picks, pool, row, transcript, k)

    # -- the input -----------------------------------------------------------------------------------------------
    def _source_sha256(self) -> str:
        with self.engine.connect() as conn:
            sha = conn.execute(select(_art.c.sha256).where(
                _art.c.id == self.run["source_artifact_id"], _art.c.account_id == self.account_id,
                _art.c.artifact_class == "SOURCE_LOCAL", _art.c.state == "COMPLETE")).scalar_one_or_none()
        if sha is None:
            raise StageFailed(SOURCE_MISSING, "no complete source artifact")
        return sha

    def _own(self, artifact_class: str, key: str) -> dict[str, Any] | None:
        """The COMPLETE artifact of this run and account under exactly ``key`` (never "the latest")."""
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.pipeline_run_id == self.run_id, _art.c.account_id == self.account_id,
                _art.c.artifact_class == artifact_class, _art.c.state == "COMPLETE",
                _art.c.producer_key == key)).mappings().first()
        return dict(row) if row is not None else None

    def _pool(self, row: dict[str, Any], config_sha256: str, transcript: dict[str, Any]) -> dict[str, Any] | None:
        """The committed pool document. None when the bytes are not the committed ones (G2 on exactly the bytes that
        are parsed: s1.select can repair that); CANDIDATE_POOL_MISMATCH when intact bytes are not this pool."""
        path = self.paths.resolve_rel(self.account_id, row["rel_path"])
        try:
            data = path.read_bytes() if artifacts.file_ok(path, row["size_bytes"]) else None
        except OSError:
            raise TransientJobError("the CANDIDATE_POOL could not be read") from None
        if data is None or len(data) != row["size_bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            return None
        try:
            pool = loads_pool(data)
        except PoolInvalid as exc:
            raise StageFailed(CANDIDATE_POOL_MISMATCH, f"the committed bytes are not a valid pool: {exc}") from None
        if not (pool_matches(pool, config_sha256=config_sha256, transcript_sha256=transcript["sha256"])
                and (row["producer"] or {}).get("pool_identity") == pool["pool_identity"]):
            raise StageFailed(CANDIDATE_POOL_MISMATCH, "the committed pool is not the pool of these inputs")
        return pool

    def _back_to_select(self, asr: AsrConfig, why: str) -> dict[str, Any]:
        """G1: the expected pool is missing or its bytes are damaged; s1.select restores it under a fresh generation."""
        self.ctx.check_cancelled()                                      # a cancelled attempt writes nothing
        try:
            new_job = transition.redirect(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                          current=RANK, target=SELECT, reason=CANDIDATE_POOL_MISSING,
                                          max_redirects=asr.limits.max_redirects_per_run)
        except transition.RedirectLimitExceeded:
            raise StageFailed(REDIRECT_LIMIT) from None
        if new_job is None:
            return {"skipped": "the fence was lost before the redirect"}
        log.info("rank.redirected", run=self.run_id, job=self.job_id, reason=CANDIDATE_POOL_MISSING, why=why)
        return {"run_id": self.run_id, "redirected": new_job, "reason": CANDIDATE_POOL_MISSING,
                "stage": SELECT.job_stage}

    # -- the fan-out ---------------------------------------------------------------------------------------------
    def _fan_out(self, seeds: list[dict[str, Any]], picks: tuple[Pick, ...], pool: dict[str, Any],
                 row: dict[str, Any], transcript: dict[str, Any], k: int) -> dict[str, Any]:
        provenance = {
            "schema": PROVENANCE_SCHEMA, "rank_algo": pool["rank_params"]["algo"], "select_algo": pool["algo"],
            "pool_schema": pool["schema"], "config_sha256": pool["config_sha256"], "pool_artifact_id": row["id"],
            "pool_sha256": row["sha256"], "pool_identity": pool["pool_identity"],
            "transcript_artifact_id": transcript["id"], "transcript_sha256": transcript["sha256"],
            "k_requested": k, "k_selected": len(picks), "candidate_ids": [pick.candidate_id for pick in picks],
            "job_id": self.job_id, "attempt": self.ctx.lease.attempt, "generation": self.run["retry_generation"],
        }
        path = self.paths.resolve_rel(self.account_id, row["rel_path"])
        expected = {row["id"]: ("COMPLETE", row["producer_key"], row["sha256"]),
                    transcript["id"]: ("COMPLETE", transcript["producer_key"], transcript["sha256"])}

        def inputs_unchanged(conn: Connection) -> None:
            # Plan G4 for the inputs: the rows the items derive from are still the committed ones, the pool in place.
            current = {r.id: (r.state, r.producer_key, r.sha256) for r in conn.execute(
                select(_art.c.id, _art.c.state, _art.c.producer_key, _art.c.sha256)
                .where(_art.c.id.in_(sorted(expected))))}
            if current != expected or not artifacts.file_ok(path, row["size_bytes"]):
                raise TransientJobError("the CANDIDATE_POOL or its TRANSCRIPT changed before the commit")

        created = transition.fan_out(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                     definition=RANK, items=seeds, ranking=RANKING, provenance=provenance,
                                     requires=inputs_unchanged,
                                     timings={"rank_s": round(self.deps.clock() - self.started, 3)})
        if created is None:
            return {"skipped": "the fence was lost before the commit"}
        log.info("rank.fanned_out", run=self.run_id, job=self.job_id, pool=row["id"], k=k, items=len(created))
        return {"run_id": self.run_id, "candidate_pool": row["id"], "k_requested": k, "k_selected": len(created),
                "content_items": [item_id for item_id, _job in created],
                "preview_jobs": [job_id for _item, job_id in created]}
