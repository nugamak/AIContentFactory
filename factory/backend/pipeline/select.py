"""s1.select: TRANSCRIPT -> CANDIDATE_POOL (S1 plan §5.2, G1, G2, G4; DECISIONS S1.3-*, S1.3-B-*).

One attempt, in this order; no database transaction is open during the core, the hashing or the file writes:

1. Fenced begin (§5.2 step 1). The job must name the run's account, and the run's frozen selection configuration
   (``config_snapshot["selection"]``, S1.3-B-SNAPSHOT) is rebuilt from its payload and must hash to its recorded
   sha256; the run's ASR pin and language must be valid. Anything else is RUN_CONFIG_INVALID. The mutable
   ``configs/selection.toml`` is never read.
2. The input (S1.3-B-INPUT): only the COMPLETE TRANSCRIPT row of this run under the EXPECTED key, recomputed from the
   run's pin as s1.transcribe computes it; without one, a fenced redirect to s1.transcribe (G1).
3. The CANDIDATE_POOL key (S1.3-B-POOL-KEY) commits that row's sha256, the frozen configuration and both algorithms.
   One logical pool per run (S1.3-B-REUSE, S1.3-POOL-IMMUTABLE): a pool the run committed for other inputs, or two
   different pools under the key, is CANDIDATE_POOL_MISMATCH. An intact pool under the key is committed by the fenced
   advance without running the core. Otherwise the TRANSCRIPT bytes must be usable (G2, then the full schema; else the
   redirect, demoting them), a broken pool is demoted, and the re-materialised bytes must hash to the sha256 that the
   run's earlier rows under the key name, else CANDIDATE_POOL_MISMATCH.
4. A cancellation check, then the pure deterministic core (``selection.pool.build_pool``; no scene input in S1.3-B,
   S1.3-B-SCENES). NO_ELIGIBLE_CANDIDATES is a fenced FAILED: no artifact, no successor, no retry.
5. A cancellation check, then the canonical bytes (``selection.pool.dumps_pool``) are written atomically in the attempt
   directory, moved to a new artifact-id path without overwrite and committed by the fenced advance (the G4 file check
   inside the transaction), which enqueues the declared successor s1.rank (S1.3-B-SUCCESSOR).

Outcomes (S1.3-B-OUTCOMES) are fenced ``transition.fail`` commits followed by a normal return. Runtime provenance (the
job, attempt, generation, timings and the expected TRANSCRIPT key) lives in the row's ``producer`` and the run's
``stage_timings``, never in the pool's bytes. The stage calls no AI and no provider, reserves no money, publishes
nothing, and reads and writes only its own account.
"""

from __future__ import annotations

import errno
import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from factory.backend.asr.frozen import FrozenAsrInvalid, for_run
from factory.backend.asr import transcript as tr
from factory.backend.asr.backend import REDIRECT_LIMIT, RUN_CONFIG_INVALID
from factory.backend.asr.config import AsrConfig
from factory.backend.core.atomic import TMP_SUFFIX, move_no_overwrite, write_atomic
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.jobs.retry import TransientJobError
from factory.backend.pipeline import artifacts, transition
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.pipeline.prepare import DiskFull
from factory.backend.pipeline.stages import SELECT, TRANSCRIBE
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.selection.config import ALGO_VERSION, RANK_VERSION, SelectionConfig, SelectionConfigError
from factory.backend.selection.pool import (
    POOL_SCHEMA,
    NoEligibleCandidates,
    PoolInvalid,
    build_pool,
    dumps_pool,
    loads_pool,
)
from factory.backend.selection.transcript_view import (
    TranscriptView,
    TranscriptViewInvalid,
    expected_transcript_key,
    view_of,
)
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import register

log = get_logger(__name__)
_art = Artifact.__table__

POOL_CLASS = "CANDIDATE_POOL"
SNAPSHOT_KEY = "selection"
SNAPSHOT_SCHEMA = 1
SNAPSHOT_FIELDS = frozenset({"schema", "payload", "sha256"})
POOL_WORK = "candidate_pool.json"
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}$")          # the language codes s1.transcribe accepts
NO_ELIGIBLE_CANDIDATES = NoEligibleCandidates.code
TRANSCRIPT_MISSING = "TRANSCRIPT_MISSING"
TRANSCRIPT_INVALID = "TRANSCRIPT_INVALID"
CANDIDATE_POOL_MISMATCH = "CANDIDATE_POOL_MISMATCH"
SOURCE_MISSING = "SOURCE_MISSING"
DISK_FULL = "DISK_FULL"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class StageFailed(Exception):
    """A domain outcome decided by the stage itself: fenced FAILED with ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


class StageLost(Exception):
    """The fence was lost mid-stage; nothing more is written."""


class SelectionSnapshotInvalid(ValueError):
    """The run's frozen selection configuration is missing, malformed or does not match its recorded identity."""


def selection_snapshot(cfg: SelectionConfig) -> dict[str, Any]:
    """The ``config_snapshot["selection"]`` block every new run carries (S1.3-B-SNAPSHOT): the configuration by value."""
    return {"schema": SNAPSHOT_SCHEMA, "payload": cfg.payload(), "sha256": cfg.identity()}


def frozen_selection(config_snapshot: Any) -> SelectionConfig:
    """The run's selection configuration, rebuilt from its frozen payload and checked against its recorded sha256."""
    block = config_snapshot.get(SNAPSHOT_KEY) if isinstance(config_snapshot, dict) else None
    if not isinstance(block, dict):
        raise SelectionSnapshotInvalid("the run has no frozen selection configuration")
    if set(block) != SNAPSHOT_FIELDS:
        raise SelectionSnapshotInvalid(f"the frozen selection block must hold exactly {sorted(SNAPSHOT_FIELDS)}")
    if type(block["schema"]) is not int or block["schema"] != SNAPSHOT_SCHEMA:
        raise SelectionSnapshotInvalid(f"the frozen selection block has an unknown schema {block['schema']!r}")
    if not (isinstance(block["sha256"], str) and _HEX64.fullmatch(block["sha256"])):
        raise SelectionSnapshotInvalid("the recorded selection identity is not a sha256 hex digest")
    try:
        return SelectionConfig.from_payload(block["payload"], expected_sha256=block["sha256"])
    except SelectionConfigError as exc:
        raise SelectionSnapshotInvalid(str(exc)) from None


def pool_producer_key(*, transcript_sha256: str, config_sha256: str, scenes_sha256: str | None = None,
                      pool_schema: int = POOL_SCHEMA, select_algo: str = ALGO_VERSION,
                      rank_algo: str = RANK_VERSION) -> str:
    """S1.3-B-POOL-KEY: the exact input bytes (the TRANSCRIPT, the scenes when used), the frozen configuration and the
    pool schema and both algorithms."""
    inputs = [transcript_sha256] + ([scenes_sha256] if scenes_sha256 is not None else [])
    return producer_key(POOL_CLASS, inputs, {"pool_schema": pool_schema, "select_algo": select_algo,
                                             "rank_algo": rank_algo, "config_sha256": config_sha256,
                                             "scenes_sha256": scenes_sha256})


def run_transcript_key(config_snapshot: Any, asr: AsrConfig, source_sha256: Callable[[], str]) -> str:
    """The key of the TRANSCRIPT a run may read: the run's pin, language and source, as s1.transcribe forms it
    (S1.3-B-INPUT; shared with s1.rank, S1.3-C-POOL-INPUT). The pin and the language are checked first
    (StageFailed RUN_CONFIG_INVALID), then ``source_sha256()`` is asked for."""
    snapshot = config_snapshot or {}
    pin = snapshot.get("asr")
    if not isinstance(pin, dict):
        raise StageFailed(RUN_CONFIG_INVALID, "the run has no pinned ASR configuration")
    name = pin.get("profile")
    if not isinstance(name, str) or name not in asr.profiles:
        raise StageFailed(RUN_CONFIG_INVALID, "the run's ASR profile is not defined")
    profile = asr.profile(name)
    if (pin.get("device"), pin.get("model"), pin.get("compute_type")) != \
            (profile.device, profile.model, profile.compute_type):
        raise StageFailed(RUN_CONFIG_INVALID, "the run's pin differs from its profile")
    language = snapshot.get("language")
    if language is not None:
        if not (isinstance(language, str) and LANGUAGE_RE.fullmatch(language.strip().lower())):
            raise StageFailed(RUN_CONFIG_INVALID, "the run's language is not a language code")
        language = language.strip().lower()
    model = asr.models[profile.model]
    return expected_transcript_key(source_sha256=source_sha256(), language=language,
                                   model_repo=model.repo, model_revision=model.revision,
                                   compute_type=profile.compute_type, asr_identity=asr.identity())


def pool_matches(pool: dict[str, Any], *, config_sha256: str, transcript_sha256: str) -> bool:
    """A valid pool document is the pool of exactly these inputs, this configuration and both algorithms (S1.3-B-REUSE;
    shared with s1.rank, S1.3-C-POOL-INPUT)."""
    return (pool["algo"] == ALGO_VERSION and pool["rank_params"]["algo"] == RANK_VERSION
            and pool["config_sha256"] == config_sha256
            and pool["inputs"] == {"transcript_sha256": transcript_sha256, "scenes_sha256": None})


@dataclass(frozen=True)
class Deps:
    """What the stage runs on. Production uses the defaults; tests pass a stub core or clock."""

    build: Callable[[TranscriptView, SelectionConfig], dict[str, Any]] = build_pool
    clock: Callable[[], float] = time.monotonic


@register(SELECT.job_stage)
def select_candidates(ctx: JobContext) -> dict[str, Any]:
    return run_stage(ctx, Deps())


def run_stage(ctx: JobContext, deps: Deps) -> dict[str, Any]:
    run_id = ctx.payload.get("run_id")
    if not isinstance(run_id, str):
        return {"skipped": "no run in the payload"}
    run = transition.begin(ctx.engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                           definition=SELECT)
    if run is None:
        return {"skipped": "this attempt does not own the run"}              # plan §5.2: return normally
    attempt = _Attempt(ctx, deps, run)
    try:
        return attempt.execute()
    except StageLost:
        return {"skipped": "the fence was lost during the stage"}
    except DiskFull as exc:
        if ctx.lease.attempt <= 1:
            raise TransientJobError(str(exc)) from None                       # plan §6.4: one transient retry
        return attempt.fail(DISK_FULL)
    except StageFailed as exc:
        return attempt.fail(exc.code)
    finally:
        attempt.cleanup()


class _Attempt:
    def __init__(self, ctx: JobContext, deps: Deps, run: dict[str, Any]) -> None:
        self.ctx, self.deps, self.run = ctx, deps, run
        self.settings, self.engine = ctx.settings, ctx.engine
        self.run_id, self.account_id = run["id"], run["account_id"]
        self.job_id, self.token = ctx.lease.job_id, ctx.lease.token
        self.paths = MediaPaths(self.settings.media_dir)
        self.started = deps.clock()

    # -- outcomes ------------------------------------------------------------------------------------------------
    def fail(self, code: str) -> dict[str, Any]:
        done = transition.fail(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token, code=code)
        log.info("select.failed", run=self.run_id, job=self.job_id, code=code, committed=done)
        return {"run_id": self.run_id, "outcome": code, "committed": done}

    def _demote(self, artifact_id: str) -> None:
        with write_transaction(self.engine) as conn:
            if not transition.owns(conn, run_id=self.run_id, job_id=self.job_id, token=self.token):
                raise StageLost()
            artifacts.demote_complete(conn, artifact_id)

    # -- the attempt ---------------------------------------------------------------------------------------------
    def execute(self) -> dict[str, Any]:
        if self.ctx.payload.get("account_id") != self.account_id:
            raise StageFailed(RUN_CONFIG_INVALID, "the job names another account")
        try:
            cfg = frozen_selection(self.run.get("config_snapshot"))
        except SelectionSnapshotInvalid as exc:
            raise StageFailed(RUN_CONFIG_INVALID, str(exc)) from None
        try:
            asr = for_run(self.run.get("config_snapshot"), self.settings.configs_dir)
        except FrozenAsrInvalid as exc:
            raise StageFailed(RUN_CONFIG_INVALID, str(exc)) from None
        expected = self._expected_transcript_key(asr)
        transcript = self._own(tr.ARTIFACT_CLASS, expected)
        if transcript is None:
            return self._back_to_transcribe(asr, broken=None)
        key = pool_producer_key(transcript_sha256=transcript["sha256"], config_sha256=cfg.identity())
        recorded = self._recorded_pool(key)                             # S1.3-POOL-IMMUTABLE: what must come back
        existing = self._own(POOL_CLASS, key)
        if existing is not None and self._intact_pool(existing, cfg, transcript):
            return self._reuse(existing)
        doc = self._usable_transcript(transcript)
        if doc is None:
            return self._back_to_transcribe(asr, broken=transcript)
        if existing is not None:
            self._demote(existing["id"])                                # G2: re-materialised under the same key
        return self._select(cfg, doc, transcript, expected, key, recorded)

    def _recorded_pool(self, key: str) -> str | None:
        """S1.3-B-REUSE: the sha256 that every pool this run committed under ``key`` names (whatever the row's state
        now), or None when it committed none. STOP when it committed the pool of other inputs, or two pools under it."""
        with self.engine.connect() as conn:
            rows = conn.execute(select(_art.c.producer_key, _art.c.sha256).where(
                _art.c.pipeline_run_id == self.run_id, _art.c.account_id == self.account_id,
                _art.c.artifact_class == POOL_CLASS)).all()
        if any(row_key != key for row_key, _sha in rows):
            raise StageFailed(CANDIDATE_POOL_MISMATCH, "the run already committed the pool of other inputs")
        if any(sha != rows[0][1] for _key, sha in rows):
            raise StageFailed(CANDIDATE_POOL_MISMATCH, "the run committed two different pools under one key")
        return rows[0][1] if rows else None

    def _expected_transcript_key(self, asr: AsrConfig) -> str:
        return run_transcript_key(self.run.get("config_snapshot"), asr, lambda: self._source()["sha256"])

    def _source(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            source = conn.execute(select(_art).where(
                _art.c.id == self.run["source_artifact_id"], _art.c.account_id == self.account_id,
                _art.c.artifact_class == "SOURCE_LOCAL", _art.c.state == "COMPLETE")).mappings().first()
        if source is None:
            raise StageFailed(SOURCE_MISSING, "no complete source artifact")
        return dict(source)

    def _own(self, artifact_class: str, key: str) -> dict[str, Any] | None:
        """The COMPLETE artifact of this run and account under exactly ``key`` (never "the latest")."""
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.pipeline_run_id == self.run_id, _art.c.account_id == self.account_id,
                _art.c.artifact_class == artifact_class, _art.c.state == "COMPLETE",
                _art.c.producer_key == key)).mappings().first()
        return dict(row) if row is not None else None

    def _read(self, row: dict[str, Any], what: str) -> bytes:
        try:
            return self.paths.resolve_rel(self.account_id, row["rel_path"]).read_bytes()
        except OSError:
            raise TransientJobError(f"the {what} could not be read") from None

    def _usable_transcript(self, row: dict[str, Any]) -> dict[str, Any] | None:
        """The TRANSCRIPT document when the file is intact (G2) and valid against the full schema, else None."""
        try:
            intact = artifacts.verify_complete(self.paths, self.account_id, row, self.ctx.check_cancelled)
        except OSError:
            raise TransientJobError("the TRANSCRIPT could not be read") from None
        if not intact:
            return None
        try:
            doc = json.loads(self._read(row, "TRANSCRIPT").decode("utf-8"))
            tr.validate_document(doc)
        except ValueError:                                              # bad UTF-8, bad JSON, TranscriptInvalid
            return None
        return doc

    def _back_to_transcribe(self, asr: AsrConfig, *, broken: dict[str, Any] | None) -> dict[str, Any]:
        """G1: the expected TRANSCRIPT is missing or unusable; s1.transcribe regenerates it under a fresh generation."""
        def demote(conn: Any) -> None:
            if broken is not None:
                artifacts.demote_complete(conn, broken["id"])

        try:
            new_job = transition.redirect(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                          current=SELECT, target=TRANSCRIBE, reason=TRANSCRIPT_MISSING,
                                          max_redirects=asr.limits.max_redirects_per_run, also=demote)
        except transition.RedirectLimitExceeded:
            raise StageFailed(REDIRECT_LIMIT) from None
        if new_job is None:
            return {"skipped": "the fence was lost before the redirect"}
        log.info("select.redirected", run=self.run_id, job=self.job_id, reason=TRANSCRIPT_MISSING,
                 demoted=broken["id"] if broken is not None else None)
        return {"run_id": self.run_id, "redirected": new_job, "reason": TRANSCRIPT_MISSING,
                "stage": TRANSCRIBE.job_stage}

    def _intact_pool(self, row: dict[str, Any], cfg: SelectionConfig, transcript: dict[str, Any]) -> bool:
        """G2 plus the pool itself: canonical, valid, and the pool of exactly these inputs and this configuration."""
        try:
            intact = artifacts.verify_complete(self.paths, self.account_id, row, self.ctx.check_cancelled)
        except OSError:
            raise TransientJobError("the CANDIDATE_POOL could not be read") from None
        if not intact:
            return False
        try:
            pool = loads_pool(self._read(row, "CANDIDATE_POOL"))
        except PoolInvalid:
            return False
        return pool_matches(pool, config_sha256=cfg.identity(), transcript_sha256=transcript["sha256"])

    def _reuse(self, row: dict[str, Any]) -> dict[str, Any]:
        next_job = transition.advance(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                      definition=SELECT, artifacts=[],
                                      timings={"select_s": round(self.deps.clock() - self.started, 3)})
        if next_job is None:
            return {"skipped": "the fence was lost before the commit"}
        log.info("select.reused", run=self.run_id, job=self.job_id, pool=row["id"])
        return {"run_id": self.run_id, "next_job_id": next_job, "candidate_pool": row["id"], "reused": True}

    # -- the selection -------------------------------------------------------------------------------------------
    def _select(self, cfg: SelectionConfig, doc: dict[str, Any], transcript: dict[str, Any], expected: str, key: str,
                recorded: str | None) -> dict[str, Any]:
        try:
            view = view_of(doc, transcript_sha256=transcript["sha256"])
        except TranscriptViewInvalid as exc:                            # passed the full schema: a contract error
            raise StageFailed(TRANSCRIPT_INVALID, str(exc)) from None
        self.ctx.check_cancelled()                                      # S1.3-B-CANCEL: immediately before the core
        t0 = self.deps.clock()
        try:
            pool = self.deps.build(view, cfg)
        except NoEligibleCandidates as exc:
            log.info("select.no_eligible_candidates", run=self.run_id, job=self.job_id, excluded=exc.excluded)
            raise StageFailed(NO_ELIGIBLE_CANDIDATES) from None
        data = dumps_pool(pool)
        core_s = round(self.deps.clock() - t0, 3)
        digest = hashlib.sha256(data).hexdigest()
        if recorded is not None and digest != recorded:
            raise StageFailed(CANDIDATE_POOL_MISMATCH, "the re-materialised pool differs from the committed one")
        self.ctx.check_cancelled()                                      # S1.3-B-CANCEL: after the core, before any write
        return self._publish(pool, data, digest, cfg, transcript, expected, key, recorded, core_s)

    def _publish(self, pool: dict[str, Any], data: bytes, digest: str, cfg: SelectionConfig,
                 transcript: dict[str, Any], expected: str, key: str, recorded: str | None,
                 core_s: float) -> dict[str, Any]:
        work = self.ctx.attempt_dir / POOL_WORK
        try:
            written = write_atomic(work, data, validate=lambda p: loads_pool(p.read_bytes()))
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise DiskFull("no room for the candidate pool") from None
            raise
        if written != digest:
            raise TransientJobError("the candidate pool was not written intact")
        artifact_id = new_ulid()
        rel = self.paths.run_rel_path(self.run_id, artifact_id, ".json")
        final = self.paths.resolve_rel(self.account_id, rel)
        final.parent.mkdir(parents=True, exist_ok=True)
        try:
            move_no_overwrite(work, final)
        except PermissionError:
            raise TransientJobError("the candidate pool file is locked") from None
        size, now = final.stat().st_size, utcnow()
        total = round(self.deps.clock() - self.started, 3)
        stats = pool["stats"]
        producer = {
            "tool": SELECT.job_stage, "pool_schema": POOL_SCHEMA, "select_algo": ALGO_VERSION, "rank_algo": RANK_VERSION,
            "pool_identity": pool["pool_identity"], "config_sha256": cfg.identity(),
            "transcript_artifact_id": transcript["id"], "transcript_sha256": transcript["sha256"],
            "transcript_producer_key": expected, "scenes_sha256": None, "repair_of_sha256": recorded,
            "job_id": self.job_id, "attempt": self.ctx.lease.attempt, "generation": self.run["retry_generation"],
            "diagnostics": {"timings_s": {"core_s": core_s, "total_s": total}},
        }
        row = {
            "id": artifact_id, "account_id": self.account_id, "pipeline_run_id": self.run_id,
            "artifact_class": POOL_CLASS, "state": "COMPLETE", "producer_key": key, "rel_path": rel,
            "sha256": digest, "size_bytes": size, "media_type": "application/json", "time_domain": "SOURCE",
            "derived_from_id": transcript["id"], "producer": producer,
            "media_info": {"candidates": stats["pool_size"], "words": stats["words"], "duration_us": pool["duration_us"],
                           "boundary_level": stats["boundary_level"], "lexicon": stats["lexicon"],
                           "scenes": stats["scenes"]},
            "retention_class": "KEEP_WITH_RUN", "created_at": now, "updated_at": now, "version": 1,
        }

        def still_there(conn: Any) -> None:
            # Plan G4: the commit checks the file is still in place before it is marked COMPLETE.
            if not artifacts.file_ok(final, size):
                raise TransientJobError("the candidate pool disappeared before the commit")

        next_job = transition.advance(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                      definition=SELECT, artifacts=[row], timings={"select_s": total},
                                      also=still_there, now=now)
        if next_job is None:
            self._discard(final)                       # nothing references it: the fenced insert never happened
            return {"skipped": "the fence was lost before the commit"}
        log.info("select.committed", run=self.run_id, job=self.job_id, pool=artifact_id,
                 candidates=stats["pool_size"], repaired=recorded is not None)
        return {"run_id": self.run_id, "next_job_id": next_job, "candidate_pool": artifact_id,
                "candidates": stats["pool_size"], "pool_identity": pool["pool_identity"],
                **({"repaired": True} if recorded is not None else {})}

    def _discard(self, path: Path) -> None:
        """Remove this attempt's own uncommitted file at once; if that fails the G4 orphan sweep removes it later."""
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("select.discard_failed", job=self.job_id, file=path.name)

    def cleanup(self) -> None:
        """Only the attempt's own work files (the attempt directory itself is swept by maintenance)."""
        work = self.settings.temp_dir / self.job_id / self.token[:8] / POOL_WORK
        for path in (work, work.with_name(work.name + TMP_SUFFIX)):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                log.warning("select.cleanup_failed", job=self.job_id, file=path.name)
