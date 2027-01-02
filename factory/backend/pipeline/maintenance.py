"""S1 housekeeping, run from the supervisor's maintenance tick (no scheduler of its own).

* ``reconcile_serial``: plan §15 + N3 (pipeline/transition.py). It only looks at runs whose
  ``current_job_id`` names a dead job, so runs without a job (every pre-activation run) are untouched.
* ``reconcile_fanout``: its counterpart for a run in fan-out, which has no current job (S1.3-C-RECONCILE): items whose
  current job is dead become FAILED, and a run whose items all FAILED is closed FAILED; a run whose items are all
  settled with at least one READY moves to QUALITY_CHECKS without a job (S1.4-FANIN). It never completes a run.
* ``sweep_staging``: plan §6.4 "staging sweep". RESERVED, FAILED and STAGED uploads older than the staging
  TTL, the staged ``.bin`` of an upload the database shows finalized, and stray staging files.
* ``sweep_media_orphans``: plan §6.4 "orphan sweep" with G4. A file is deleted only when no artifact row
  references it (checked again inside BEGIN IMMEDIATE) and nothing could still commit it:
  - ``src/<upload_id><ext>``: only finalize commits it, and finalize refuses an upload older than
    TTL - margin; so the upload's manifest must be gone or past the TTL, and the file older than the TTL;
  - ``runs/<run>/<artifact_id><ext>``: only the attempt that wrote it commits it, and an S2 job commits into a
    terminal run (DECISIONS S2.2-SWEEP); so the run must have no LEASED / RUNNING job, whatever the run's state,
    and the file must be older than the lease timeout.
* ``sweep_attempt_dirs``: ``data/temp/<job_id>/<token[:8]>`` of S1 and S2 jobs that no held lease owns,
  plus stale, marked Daily cut directories and, on Windows, verified Studio duplicates after successful handoff.
* ``close_unleasable_gpu_jobs``: plan §5.5 "GPU job that can never be leased". An ASR job pinned to the GPU that has
  been ready for ``gpu_unleasable_timeout_s`` while the GPU has been CONTINUOUSLY and DEFINITIVELY unavailable for as long is cancelled by the
  system with the marker ``GPU_DISABLED`` (reconcile_serial turns it into the run's FAILED ``GPU_DISABLED``). A GPU
  that is merely busy (WAITING_RESOURCE with a healthy GPU) is untouched. No attempt is consumed and no retry loop exists.

Authority is the database (artifact rows, run state, job leases) plus the TTL / lease-timeout margins;
the API's in-process upload locks are never consulted. Directories are listed before the database is
read, so an attempt that starts after the snapshot is never mistaken for an orphan. Only names this
module generates (ULIDs) are considered; anything else is left alone. The BEGIN IMMEDIATE re-check gives a
consistent snapshot; the unlink happens after it, so safety rests on the TTL / lease margins and on every
committer re-checking its files inside its own transaction, not on holding the lock. Deleting never raises: a
locked file is skipped and retried on the next tick, and one failing account or job never stops the others.
Nothing here enqueues a job or starts a run.
"""

from __future__ import annotations

import re
import shutil
import stat
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, select, update

from factory.backend.asr.device import PROBE_STATE_KEY
from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job, PipelineRun
from factory.backend.jobs.control import read_state
from factory.backend.jobs.fence import HELD_STATES
from factory.backend.jobs.states import LEASABLE, TERMINAL, JobState, ResourceClass, check_transition
from factory.backend.pipeline import transition
from factory.backend.pipeline.storage import ULID_RE, MediaPaths, UploadState, daily_cut_prefix, read_manifest
from factory.backend.settings import Settings
from factory.backend.workers.asr_runtime import ASR_STAGES, GPU_DISABLED, marker
from factory.backend.workers.gpu_probe import definitive_outage, probe_ttl_s

log = get_logger(__name__)

_art = Artifact.__table__
_run = PipelineRun.__table__
_jobs = Job.__table__
SWEPT_STAGE_PREFIXES = ("s1.", "s2.")          # the stages whose attempt directories this module judges


def run_once(settings: Settings, engine: Engine, now: datetime | None = None) -> dict[str, Any]:
    """One maintenance pass. Each part is isolated: one failing never stops the others."""
    now = now or utcnow()
    paths = MediaPaths(settings.media_dir)
    parts: dict[str, Callable[[], Any]] = {
        "closed_runs": lambda: transition.reconcile_serial(engine, now=now),
        "fan_out_runs": lambda: transition.reconcile_fanout(engine, now=now),
        "staging": lambda: sweep_staging(settings, engine, paths, now=now),
        "orphans": lambda: sweep_media_orphans(settings, engine, paths, now=now),
        "attempt_dirs": lambda: sweep_attempt_dirs(settings, engine),
        "gpu_disabled": lambda: close_unleasable_gpu_jobs(settings, engine, now=now),
    }
    result: dict[str, Any] = {}
    for name, part in parts.items():
        try:
            result[name] = part()
        except Exception as exc:  # noqa: BLE001 - housekeeping must never take the supervisor down
            log.warning("pipeline.maintenance.failed", part=name, error=type(exc).__name__)
            result[name] = None
    return result


def _remove(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError as exc:                                  # e.g. still open on Windows: next tick
        log.warning("pipeline.maintenance.remove_failed", path=str(path), error=type(exc).__name__)
        return False


def _age_s(path: Path) -> float:
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return 0.0


def _account_dirs(paths: MediaPaths) -> list[tuple[str, Path]]:
    if not paths.root.is_dir():
        return []
    return [(d.name, d) for d in sorted(paths.root.iterdir()) if d.is_dir() and ULID_RE.fullmatch(d.name)]


def _isolated(part: str, key: str, fn: Callable[[], int]) -> int:
    """One account / job failing (a malformed manifest, a directory vanishing mid-pass) never stops the rest."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        log.warning("pipeline.maintenance.item_failed", part=part, key=key, error=type(exc).__name__)
        return 0


def _expired(manifest: Any, ttl: timedelta, now: datetime) -> bool | None:
    """Whether the upload is past its TTL; None when ``created_at`` is unusable (treated as no manifest)."""
    try:
        return bool(manifest.created + ttl <= now)
    except (ValueError, TypeError):
        return None


def _ulid_stem(path: Path) -> str | None:
    stem = path.name.split(".", 1)[0]
    return stem if ULID_RE.fullmatch(stem) else None


# -- staging (plan §6.4) -------------------------------------------------------------------------------


def sweep_staging(settings: Settings, engine: Engine, paths: MediaPaths, *, now: datetime) -> int:
    return sum(_isolated("staging", account_id,
                         lambda a=account_id, d=account_dir: _sweep_staging_account(settings, engine, a, d, now))
               for account_id, account_dir in _account_dirs(paths))


def _sweep_staging_account(settings: Settings, engine: Engine, account_id: str, account_dir: Path,
                           now: datetime) -> int:
    ttl = timedelta(seconds=settings.staging_ttl_s)
    removed = 0
    staging = account_dir / "staging"
    if staging.is_dir():
        files = sorted(staging.iterdir())                       # listed before the database is read
        uploads = {stem for f in files if (stem := _ulid_stem(f))}
        with engine.connect() as conn:
            finalized = set(conn.execute(select(_run.c.source_upload_id).where(
                _run.c.account_id == account_id, _run.c.source_upload_id.in_(sorted(uploads)))).scalars())
        for upload_id in sorted(uploads):
            manifest_path = staging / f"{upload_id}.json"
            part, staged = staging / f"{upload_id}.part", staging / f"{upload_id}.bin"
            try:
                manifest = read_manifest(manifest_path)
            except (OSError, ValueError, TypeError):
                manifest = None
            expired = None if manifest is None or manifest.account_id != account_id else _expired(manifest, ttl, now)
            if expired is None:
                # Stray staging files without a usable manifest: only once they are older than the TTL.
                for f in (manifest_path, part, staged):
                    if f.exists() and _age_s(f) >= settings.staging_ttl_s:
                        removed += _remove(f)
                continue
            if upload_id in finalized and staged.exists():
                removed += _remove(staged)                      # the run owns its source elsewhere
            if expired:
                data_gone = True
                for f in (part, staged):
                    if f.exists():
                        ok = _remove(f)
                        removed += ok
                        data_gone = data_gone and ok
                if data_gone and manifest_path.exists():       # manifest last: a locked file keeps its manifest
                    removed += _remove(manifest_path)
            elif manifest.state == UploadState.FAILED and part.exists():
                removed += _remove(part)
    return removed


# -- orphan files under src/ and runs/ (plan §6.4 + G4) ---------------------------------------------------


def sweep_media_orphans(settings: Settings, engine: Engine, paths: MediaPaths, *, now: datetime) -> int:
    removed = 0
    for account_id, account_dir in _account_dirs(paths):
        removed += _isolated("orphans", account_id,
                             lambda a=account_id, d=account_dir: _sweep_src(settings, engine, paths, a, d / "src", now))
        runs_dir = account_dir / "runs"
        run_dirs = _isolated_list(runs_dir)
        for run_dir in run_dirs:
            if run_dir.is_dir() and ULID_RE.fullmatch(run_dir.name):
                removed += _isolated("orphans", run_dir.name,
                                     lambda a=account_id, r=run_dir: _sweep_run_dir(settings, engine, a, r))
    return removed


def _isolated_list(directory: Path) -> list[Path]:
    try:
        return sorted(directory.iterdir()) if directory.is_dir() else []
    except OSError:
        return []


def _unreferenced(engine: Engine, account_id: str, rels: list[str]) -> set[str]:
    with engine.connect() as conn:
        used = set(conn.execute(select(_art.c.rel_path).where(
            _art.c.account_id == account_id, _art.c.rel_path.in_(rels))).scalars())
    return {r for r in rels if r not in used}


def _sweep_src(settings: Settings, engine: Engine, paths: MediaPaths, account_id: str, src: Path,
               now: datetime) -> int:
    if not src.is_dir():
        return 0
    files = {f"src/{f.name}": f for f in sorted(src.iterdir()) if f.is_file() and _ulid_stem(f)}
    removed = 0
    ttl = timedelta(seconds=settings.staging_ttl_s)
    for rel in sorted(_unreferenced(engine, account_id, list(files))):
        f = files[rel]
        if _age_s(f) < settings.staging_ttl_s:
            continue
        try:
            manifest = read_manifest(paths.manifest(account_id, _ulid_stem(f) or ""))
        except (OSError, ValueError, TypeError):
            manifest = None
        if manifest is not None and _expired(manifest, ttl, now) is False:
            continue                                            # its finalize may still commit it
        with write_transaction(engine) as conn:                 # G4: decided under BEGIN IMMEDIATE
            owned = conn.execute(select(_art.c.id).where(_art.c.account_id == account_id,
                                                         _art.c.rel_path == rel)).first()
        if owned is None:
            removed += _remove(f)
    return removed


def _sweep_run_dir(settings: Settings, engine: Engine, account_id: str, run_dir: Path) -> int:
    run_id = run_dir.name
    files = {f"runs/{run_id}/{f.name}": f for f in sorted(run_dir.iterdir()) if f.is_file() and _ulid_stem(f)}
    candidates = [rel for rel in sorted(_unreferenced(engine, account_id, list(files)))
                  if _age_s(files[rel]) >= settings.lease_ttl_s]
    if not candidates:
        return 0
    with write_transaction(engine) as conn:                     # G4: decided under BEGIN IMMEDIATE
        run = conn.execute(select(_run.c.state, _run.c.account_id, _run.c.current_job_id)
                           .where(_run.c.id == run_id)).first()
        # Held by a job of this run, or by the run's current job (the fence's own key), whichever applies.
        held_by = _jobs.c.pipeline_id == run_id
        if run is not None and run.current_job_id is not None:
            held_by = held_by | (_jobs.c.id == run.current_job_id)
        held = conn.execute(select(_jobs.c.id).where(held_by, _jobs.c.state.in_(HELD_STATES))).first()
        still_unreferenced = set(candidates) - set(conn.execute(select(_art.c.rel_path).where(
            _art.c.account_id == account_id, _art.c.rel_path.in_(candidates))).scalars())
    if run is not None and run.account_id != account_id:
        return 0                                                # never across accounts
    if run is None:
        # No run: nothing can commit into this directory (artifact rows need the run). Wait the TTL anyway.
        eligible = [r for r in still_unreferenced if _age_s(files[r]) >= settings.staging_ttl_s]
    elif held is None:
        eligible = sorted(still_unreferenced)
    else:
        # A held attempt may still commit its outputs, whatever the run's state: an S2 job commits into a
        # terminal run (S2.2-SWEEP). Once its lease is reclaimed or lost, the age rule above decides again.
        eligible = []
    return sum(_remove(files[r]) for r in eligible)


# -- attempt directories ----------------------------------------------------------------------------


def _sweep_daily_cut(settings: Settings, job_id: str, attempt: Path) -> int:
    # Only the new, job-bound TemporaryDirectory namespace is ours. Never infer
    # ownership from the contents of a legacy tmp* folder or from its age alone.
    if not re.fullmatch(daily_cut_prefix(job_id) + r"[a-z0-9_]{8}", attempt.name):
        return 0
    try:
        expected = settings.data_dir.resolve(strict=True) / "temp" / job_id / attempt.name
        if attempt.resolve(strict=True) != expected or _age_s(attempt) < settings.lease_ttl_s:
            return 0
        shutil.rmtree(expected)
        return 1
    except (OSError, RuntimeError):
        # Locked Windows files are retried on the next maintenance pass.
        return 0


def _attempt_directory(path: Path) -> bool:
    """Do not list children through symlinks or Windows junctions."""
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def sweep_attempt_dirs(settings: Settings, engine: Engine) -> int:
    """Count attempts cleaned. Studio retains the directory and all recovery metadata."""
    temp = settings.temp_dir
    if not _attempt_directory(temp):
        return 0
    listed = {d.name: [t for t in _isolated_list(d) if _attempt_directory(t)] for d in _isolated_list(temp)
              if ULID_RE.fullmatch(d.name) and _attempt_directory(d)}  # listed before the database is read
    if not listed:
        return 0
    with engine.connect() as conn:
        jobs = {r.id: r for r in conn.execute(select(_jobs.c.id, _jobs.c.stage, _jobs.c.state, _jobs.c.lease_token)
                                                  .where(_jobs.c.id.in_(sorted(listed))))}
    removed = 0
    for job_id, attempts in listed.items():
        job = jobs.get(job_id)
        if job is not None and job.stage == "creative.studio.muse_mock" and job.state == JobState.COMPLETED:
            from factory.backend.pipeline import studio_scratch

            for attempt in attempts:
                removed += _isolated("studio", job_id, lambda path=attempt: studio_scratch.sweep(
                    settings, engine, job_id, path))
            continue
        if job is not None and job.stage == "creative.daily.assembly":
            if job.state in TERMINAL or job.state == JobState.DEAD_LETTER:
                removed += sum(_sweep_daily_cut(settings, job_id, attempt) for attempt in attempts)
            continue
        if job is None or not job.stage.startswith(SWEPT_STAGE_PREFIXES):
            continue                                            # not ours to judge
        current = (job.lease_token or "")[:8] if job.state in HELD_STATES else None
        for attempt in attempts:
            if attempt.name == current or _age_s(attempt) < settings.lease_ttl_s:
                continue
            shutil.rmtree(attempt, ignore_errors=True)
            removed += not attempt.exists()
        if current is None:
            try:
                (temp / job_id).rmdir()                         # only if empty
            except OSError:
                pass
    return removed


# -- GPU ASR job that can never be leased (plan §5.5) -----------------------------------------------------


def close_unleasable_gpu_jobs(settings: Settings, engine: Engine, *, now: datetime) -> list[str]:
    """Cancel (marker ``GPU_DISABLED``) ASR GPU jobs that waited ``gpu_unleasable_timeout_s`` while the GPU has been
    CONTINUOUSLY and DEFINITIVELY unavailable for at least as long. All of these must hold, and are re-checked inside
    the write transaction (the probe store uses the same lock, so no usable result can slip in between):

    * the stored probe is fresh and DEFINITIVE_UNAVAILABLE with a valid ``unusable_since``;
    * ``now - unusable_since >= gpu_unleasable_timeout_s``;
    * the job itself became ready at least ``gpu_unleasable_timeout_s`` ago and is leasable and unleased.

    UNKNOWN evidence (timeout, crash, bad output, stale, missing, a restart that has not probed yet) and a busy but
    healthy GPU never terminalize a job. No attempt is consumed."""
    timeout_s = settings.gpu_unleasable_timeout_s
    ttl_s = probe_ttl_s(settings)

    def outage_long_enough(conn) -> bool:
        outage = definitive_outage(read_state(conn, PROBE_STATE_KEY), now, ttl_s)
        return outage is not None and outage.total_seconds() >= timeout_s

    with engine.connect() as conn:                          # cheap pre-check: the common case never takes the write lock
        if not outage_long_enough(conn):
            return []
    cutoff = now - timedelta(seconds=timeout_s)
    leasable = [s.value for s in LEASABLE]
    reason = f"the GPU has been definitively unavailable for at least {int(timeout_s)} s"
    closed: list[str] = []
    with write_transaction(engine) as conn:
        if not outage_long_enough(conn):                    # revalidated under the write lock
            return []
        rows = conn.execute(select(_jobs.c.id, _jobs.c.state).where(
            _jobs.c.stage.in_(sorted(ASR_STAGES)), _jobs.c.resource_class == ResourceClass.GPU.value,
            _jobs.c.state.in_(leasable), _jobs.c.lease_token.is_(None), _jobs.c.next_attempt_at <= cutoff)
            .order_by(_jobs.c.id)).all()
        for job_id, state in rows:
            check_transition(state, JobState.CANCELLED)
            changed = conn.execute(update(_jobs).where(
                _jobs.c.id == job_id, _jobs.c.state == state, _jobs.c.lease_token.is_(None))
                .values(state=JobState.CANCELLED.value, last_error=marker(GPU_DISABLED, reason), finished_at=now,
                        updated_at=now)).rowcount
            if changed == 1:
                closed.append(job_id)
    return closed
