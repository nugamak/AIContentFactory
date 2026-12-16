"""Local source ingest for S1: reserve -> stage the raw bytes -> finalize (S1 plan §4, §6.1–§6.3).

* reserve:  a disk / size check and a RESERVED manifest; no database row.
* stage:    the raw stream goes to ``<upload_id>.part`` (exclusive create), is hashed while written,
            fsynced, then moved to ``<upload_id>.bin`` without overwrite; the manifest becomes STAGED.
* cancel:   (plan N5) a RESERVED or STAGED upload becomes FAILED and its staged files are removed. A
            finalized upload is never touched: cancel never deletes a source.
* finalize: "Start processing". File first, then one short BEGIN IMMEDIATE transaction:
            - new sha256: the staged file moves to ``src/<upload_id><ext>`` (no overwrite), then the
              SOURCE_LOCAL artifact (the person's structured rights attestation, version 1), the
              PipelineRun and the audit rows are written;
            - known sha256: only "confirm current rights" is possible (PD-RIGHTSEVIDENCE, plan O4); a
              compare-and-set raises the rights version, the run is created on the existing artifact;
              if that artifact's file is missing, the staged bytes restore it first (plan G5).
            Replays: the same Idempotency-Key with the same body returns the same run; a second
            finalize of an upload is refused (UNIQUE (account_id, source_upload_id)).

New runs freeze their processing configuration before file placement. Both finalize transactions
create the QUEUED run, its one s1.prepare job and current_job_id together (S1 Activation F1).
Pre-activation development rows are preserved and never activated automatically.

Filesystem work never happens inside a database transaction; callers serialise work on one
upload with a per-upload lock (the API runs in one process).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from collections.abc import Callable
from typing import Any, BinaryIO

from sqlalchemy import Connection, Engine, insert, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from factory.backend.core.atomic import move_no_overwrite, sha256_file
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Artifact, AuditLog, PipelineRun
from factory.backend.pipeline.rights_history import retain_current
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.pipeline.activation import ActivationError, snapshot_for_new_run
from factory.backend.pipeline.stem_origin import check_import
from factory.backend.pipeline.stages import ENTRY, run_resource_class
from factory.backend.settings import Settings
from factory.backend.pipeline.storage import (
    Manifest,
    MediaPaths,
    UploadState,
    display_name,
    read_manifest,
    source_extension,
    write_manifest,
)
from factory.backend.services import audit

_art = Artifact.__table__
_run = PipelineRun.__table__

RIGHTS_CLASSES = ("OWN", "LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER", "UNKNOWN")
EVIDENCE_REQUIRED = frozenset({"LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER"})
MAX_RIGHTS_TEXT = 2000
DEFAULT_CANDIDATES = 5
GIB = 1024**3


class IngestError(Exception):
    """A refused ingest command. ``code`` is stable for the UI; ``message`` is safe to show."""

    def __init__(self, code: str, message: str, status: int = 409, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.extra = extra


# -- rights ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attestation:
    rights_class: str
    basis: str | None
    evidence_note: str | None


@dataclass(frozen=True)
class ConfirmCurrent:
    expected_rights_version: int | None                     # None -> refused with the current attestation


def _text(value: str | None) -> str | None:
    """Rights text as stored: surrounding whitespace removed; whitespace-only counts as missing."""
    if value is None:
        return None
    value = value.strip()
    return value or None


def check_attestation(rights_class: str, basis: str | None, evidence_note: str | None) -> Attestation:
    """PD-LOCALRIGHTS / PD-RIGHTSEVIDENCE: basis for every non-UNKNOWN class; evidence for the external ones."""
    if rights_class not in RIGHTS_CLASSES:
        raise IngestError("RIGHTS_CLASS_UNKNOWN", "Unknown rights class.", 422)
    basis, evidence_note = _text(basis), _text(evidence_note)
    for value in (basis, evidence_note):
        if value is not None and len(value) > MAX_RIGHTS_TEXT:
            raise IngestError("RIGHTS_TEXT_TOO_LONG", f"Rights text is limited to {MAX_RIGHTS_TEXT} characters.", 422)
    if rights_class != "UNKNOWN" and basis is None:
        raise IngestError("RIGHTS_BASIS_REQUIRED", "Say why you may use this file (the basis).", 422)
    if rights_class in EVIDENCE_REQUIRED and evidence_note is None:
        raise IngestError("RIGHTS_EVIDENCE_REQUIRED",
                          "This rights class needs an evidence reference or note (licence, link, agreement).", 422)
    return Attestation(rights_class, basis, evidence_note)


# -- reserve ----------------------------------------------------------------------------------------


def account_id_for_slug(engine: Engine, slug: str) -> str:
    with engine.connect() as conn:
        account_id = conn.execute(select(Account.id).where(Account.slug == slug)).scalar_one_or_none()
    if account_id is None:
        raise IngestError("ACCOUNT_NOT_FOUND", "Unknown account.", 404)
    return account_id


def _outstanding_reserved_bytes(paths: MediaPaths, *, now: datetime, ttl_s: float) -> int:
    """Bytes promised to unexpired RESERVED uploads. An abandoned reservation stops counting at its TTL."""
    total = 0
    for path in paths.all_manifests():
        try:
            manifest = read_manifest(path)
        except (OSError, ValueError, TypeError):
            continue                                       # unreadable leftovers never block new uploads
        if (manifest is not None and manifest.state == UploadState.RESERVED
                and manifest.created + timedelta(seconds=ttl_s) > now):
            total += manifest.size
    return total


def reserve(paths: MediaPaths, *, account_id: str, size: int, name: str | None, max_bytes: int,
            disk_critical_gb: float, staging_ttl_s: float, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    if size <= 0:
        raise IngestError("UPLOAD_EMPTY", "The file is empty.", 422)
    if size > max_bytes:
        raise IngestError("UPLOAD_TOO_LARGE", "The file is larger than the allowed upload size.", 413)
    staging = paths.staging_dir(account_id)
    staging.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(staging).free
    if free < disk_critical_gb * GIB:
        raise IngestError("DISK_CRITICAL", "Free disk space is below the critical threshold.", 507)
    if free < 1.2 * (size + _outstanding_reserved_bytes(paths, now=now, ttl_s=staging_ttl_s)):
        raise IngestError("DISK_INSUFFICIENT", "Not enough free disk space for this file.", 507)
    upload_id = new_ulid()
    original = display_name(name)
    manifest = Manifest(upload_id=upload_id, account_id=account_id, state=UploadState.RESERVED, size=size,
                        original_name=original, ext=source_extension(original), created_at=now.isoformat())
    write_manifest(paths.manifest(account_id, upload_id), manifest)
    return {"upload_id": upload_id, "size": size, "state": manifest.state}


# -- stage ------------------------------------------------------------------------------------------


class StageWriter:
    """Writes one upload's bytes to its .part file (exclusive create) and hashes them on the way."""

    def __init__(self, path: Path, expected_size: int) -> None:
        self.path = path
        self.expected_size = expected_size
        self.size = 0
        self._hash = hashlib.sha256()
        self._fh: BinaryIO | None = path.open("xb")

    def write(self, data: bytes) -> None:
        assert self._fh is not None
        self.size += len(data)
        if self.size > self.expected_size:
            raise IngestError("UPLOAD_SIZE_MISMATCH", "More bytes arrived than were announced.", 400)
        self._hash.update(data)
        self._fh.write(data)

    def finish(self) -> str:
        assert self._fh is not None
        self._fh.flush()
        os.fsync(self._fh.fileno())
        self._fh.close()
        self._fh = None
        if self.size != self.expected_size:
            raise IngestError("UPLOAD_SIZE_MISMATCH", "The upload ended before all bytes arrived.", 400)
        return self._hash.hexdigest()

    def abort(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        self.path.unlink(missing_ok=True)


def _load(paths: MediaPaths, account_id: str, upload_id: str) -> Manifest:
    manifest = read_manifest(paths.manifest(account_id, upload_id))
    if manifest is None or manifest.account_id != account_id:
        raise IngestError("UPLOAD_NOT_FOUND", "Unknown upload.", 404)
    return manifest


def _fail(paths: MediaPaths, manifest: Manifest, reason: str) -> None:
    """RESERVED / STAGED -> FAILED (terminal) and remove the staged bytes. Never touches src/."""
    manifest.state = UploadState.FAILED
    manifest.failed_reason = reason
    write_manifest(paths.manifest(manifest.account_id, manifest.upload_id), manifest)
    paths.part(manifest.account_id, manifest.upload_id).unlink(missing_ok=True)
    paths.staged(manifest.account_id, manifest.upload_id).unlink(missing_ok=True)


def begin_stage(paths: MediaPaths, *, account_id: str, upload_id: str, content_length: int | None) -> StageWriter:
    manifest = _load(paths, account_id, upload_id)
    if manifest.state != UploadState.RESERVED:
        raise IngestError("UPLOAD_NOT_RESERVED", "This upload is not waiting for its bytes.", 409,
                          state=manifest.state)
    if content_length != manifest.size:
        _fail(paths, manifest, "content length differs from the reserved size")
        raise IngestError("UPLOAD_SIZE_MISMATCH", "The announced size differs from the reserved size.", 400)
    try:
        return StageWriter(paths.part(account_id, upload_id), manifest.size)
    except FileExistsError:
        # A previous attempt died mid-transfer. FAILED is terminal: the client reserves a new upload.
        _fail(paths, manifest, "an earlier transfer did not finish")
        raise IngestError("UPLOAD_FAILED", "An earlier transfer of this upload did not finish; start again.") from None


def complete_stage(engine: Engine, paths: MediaPaths, writer: StageWriter, *, account_id: str,
                   upload_id: str, now: datetime | None = None) -> dict[str, Any]:
    """After the last byte: fsync, move .part -> .bin (no overwrite), manifest STAGED."""
    manifest = _load(paths, account_id, upload_id)
    try:
        sha = writer.finish()
        move_no_overwrite(writer.path, paths.staged(account_id, upload_id))
    except BaseException as exc:
        writer.abort()
        _fail(paths, manifest, "the transfer could not be completed")
        if isinstance(exc, IngestError):
            raise
        if isinstance(exc, FileExistsError):
            raise IngestError("UPLOAD_FAILED", "This upload was already staged.") from None
        if isinstance(exc, PermissionError):
            raise IngestError("FILE_LOCKED", "The file is locked by another program; try again.", 503) from None
        raise
    manifest.state = UploadState.STAGED
    manifest.sha256 = sha
    manifest.staged_at = (now or utcnow()).isoformat()
    write_manifest(paths.manifest(account_id, upload_id), manifest)
    return {"upload_id": upload_id, "sha256": sha, "size": manifest.size,
            "duplicate": duplicate_info(engine, account_id, sha)}


def abort_stage(paths: MediaPaths, writer: StageWriter, *, account_id: str, upload_id: str, reason: str) -> None:
    """Disconnect or error mid-transfer: delete .part, manifest RESERVED -> FAILED."""
    writer.abort()
    manifest = read_manifest(paths.manifest(account_id, upload_id))
    if manifest is not None and manifest.state == UploadState.RESERVED:
        _fail(paths, manifest, reason)


def _existing_source(conn: Connection, account_id: str, sha: str) -> dict[str, Any] | None:
    row = conn.execute(select(_art).where(
        _art.c.account_id == account_id, _art.c.artifact_class == "SOURCE_LOCAL", _art.c.state == "COMPLETE",
        _art.c.sha256 == sha)).mappings().first()
    return dict(row) if row else None


def _current_rights(source: dict[str, Any]) -> dict[str, Any]:
    return {"class": source["rights_class"], "version": source["rights_version"]}


def duplicate_info(engine: Engine, account_id: str, sha: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        source = _existing_source(conn, account_id, sha)
        if source is None:
            return None
        runs = conn.execute(select(_run.c.id).where(_run.c.account_id == account_id,
                                                    _run.c.source_artifact_id == source["id"])
                            .order_by(_run.c.created_at)).scalars().all()
    return {"artifact_id": source["id"], "current_rights": _current_rights(source), "runs": list(runs)}


# -- cancel (plan N5) -------------------------------------------------------------------------------


def _run_for_upload(conn: Connection, account_id: str, upload_id: str) -> dict[str, Any] | None:
    row = conn.execute(select(_run).where(_run.c.account_id == account_id,
                                          _run.c.source_upload_id == upload_id)).mappings().first()
    return dict(row) if row else None


def cancel(engine: Engine, paths: MediaPaths, *, account_id: str, upload_id: str) -> dict[str, Any]:
    """Discard an unfinished upload. Idempotent; refused once the upload is finalized."""
    with engine.connect() as conn:
        run = _run_for_upload(conn, account_id, upload_id)
    if run is not None:
        raise IngestError("UPLOAD_ALREADY_FINALIZED", "This upload already started processing.", 409,
                          run_id=run["id"])
    manifest = _load(paths, account_id, upload_id)
    if manifest.state == UploadState.FINALIZED:
        raise IngestError("UPLOAD_ALREADY_FINALIZED", "This upload already started processing.", 409,
                          run_id=manifest.finalized_run_id)
    if manifest.state == UploadState.FAILED:
        # Already discarded: make sure nothing staged is left, then answer the same way again.
        paths.part(account_id, upload_id).unlink(missing_ok=True)
        paths.staged(account_id, upload_id).unlink(missing_ok=True)
    else:
        _fail(paths, manifest, "cancelled")
    return {"upload_id": upload_id, "state": UploadState.FAILED}


# -- finalize ---------------------------------------------------------------------------------------


def request_sha256(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def _run_dto(conn: Connection, run: dict[str, Any], **flags: bool) -> dict[str, Any]:
    created = run["created_at"]
    # Report the original import snapshot on replay too. Never expose producer metadata or paths.
    producer = conn.execute(select(_art.c.producer).where(
        _art.c.account_id == run["account_id"], _art.c.id == run["source_artifact_id"],
        _art.c.artifact_class == "SOURCE_LOCAL")).scalar_one_or_none()
    origin = (producer or {}).get("stem_origin")
    status = origin.get("status") if isinstance(origin, dict) else None
    return {
        "id": run["id"], "state": run["state"], "title": run["title"],
        "source_artifact_id": run["source_artifact_id"], "source_upload_id": run["source_upload_id"],
        # N8: what the run was created under, not the source's current rights
        "rights_snapshot": {"class": run["rights_class_snapshot"], "version": run["rights_version_snapshot"]},
        "requested_candidates": run["requested_candidates"],
        "created_at": created.isoformat() if isinstance(created, datetime) else created,
        **({"stem_origin": status} if status in ("RECORDED", "UNVERIFIED") else {}),
        **flags,
    }


def _replay(conn: Connection, account_id: str, client_request_id: str, body_sha: str,
            upload_id: str) -> dict[str, Any] | None:
    """Same key + same body -> the existing run. Same key + other body -> 409. A finalized upload -> 409."""
    row = conn.execute(select(_run).where(_run.c.account_id == account_id,
                                          _run.c.client_request_id == client_request_id)).mappings().first()
    if row is not None:
        if row["client_request_sha256"] != body_sha:
            raise IngestError("IDEMPOTENCY_KEY_REUSED", "This request key was already used for a different request.")
        snapshot = row["config_snapshot"] or {}
        if snapshot.get("schema") == 1 and row["state"] == "QUEUED" and row["current_job_id"] is None:
            raise IngestError("LEGACY_RUN_NOT_ACTIVATED",
                              "This development run predates activation; start a new upload.", run_id=row["id"])
        return _run_dto(conn, dict(row), replayed=True)
    run = _run_for_upload(conn, account_id, upload_id)
    if run is not None:
        raise IngestError("UPLOAD_ALREADY_FINALIZED", "This upload already started processing.", run_id=run["id"])
    return None


def _check_finalizable(manifest: Manifest, *, ttl_s: float, margin_s: float, now: datetime) -> str:
    if manifest.state != UploadState.STAGED:
        raise IngestError("UPLOAD_NOT_STAGED", "The file has not been fully received.", 409, state=manifest.state)
    if manifest.created + timedelta(seconds=ttl_s - margin_s) <= now:
        raise IngestError("UPLOAD_EXPIRED", "This upload is too old to start; upload the file again.")
    assert manifest.sha256 is not None
    return manifest.sha256


def _title(manifest: Manifest, title: str | None) -> str:
    title = _text(title)
    if title is None and manifest.original_name:
        title = Path(manifest.original_name).stem.strip() or None
    return (title or "Untitled")[:200]


def _run_values(*, account_id: str, upload_id: str, source_id: str, rights_class: str, rights_version: int,
                title: str, candidates: int, client_request_id: str, body_sha: str, actor: str,
                now: datetime, config_snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": new_ulid(), "account_id": account_id, "producer": "CLIPPING", "template": "LONG_VIDEO_TO_SHORTS",
        "title": title, "state": "QUEUED", "rights_class_snapshot": rights_class,
        "rights_version_snapshot": rights_version, "source_artifact_id": source_id, "source_upload_id": upload_id,
        "config_snapshot": config_snapshot,
        "requested_candidates": candidates, "paid_ai_opt_in": False, "retry_generation": 0, "stage_timings": {},
        "client_request_id": client_request_id, "client_request_sha256": body_sha, "created_by": actor,
        "created_at": now, "updated_at": now, "version": 1,
    }


def _create_run_with_prepare_in(conn: Connection, values: dict[str, Any], *, now: datetime) -> None:
    """Called only inside the same write transaction as source/rights/audit changes."""
    conn.execute(insert(_run).values(**values))
    run_id, account_id = values["id"], values["account_id"]
    job = enqueue_in(conn, JobSpec(
        stage=ENTRY.job_stage, resource_class=run_resource_class(ENTRY, values["config_snapshot"]),
        payload={"run_id": run_id, "account_id": account_id, "generation": 0},
        idempotency_key=ENTRY.key(run_id, 0), pipeline_id=run_id, account_id=account_id), now=now)
    if not job.created:
        raise IngestError("ACTIVATION_CONFLICT", "Processing could not be scheduled safely.", 503)
    changed = conn.execute(update(_run).where(
        _run.c.id == run_id, _run.c.account_id == account_id, _run.c.state == "QUEUED",
        _run.c.current_job_id.is_(None)).values(current_job_id=job.job_id)).rowcount
    if changed != 1:
        raise IngestError("ACTIVATION_CONFLICT", "Processing could not be scheduled safely.", 503)


def _activation_snapshot(engine: Engine, settings: Settings, account_id: str, now: datetime) -> dict[str, Any]:
    try:
        return snapshot_for_new_run(engine, settings, account_id, now)
    except ActivationError as exc:
        raise IngestError(exc.code, str(exc), exc.status) from None


def _read_run(conn: Connection, run_id: str) -> dict[str, Any]:
    return dict(conn.execute(select(_run).where(_run.c.id == run_id)).mappings().one())


def _same_file(path: Path, size: int, sha: str) -> bool:
    return path.is_file() and path.stat().st_size == size and sha256_file(path) == sha


def finalize(engine: Engine, paths: MediaPaths, *, settings: Settings, account_id: str, upload_id: str, client_request_id: str,
             rights: Attestation | ConfirmCurrent, title: str | None, candidates: int | None, actor: str,
             staging_ttl_s: float, finalize_margin_s: float, now: datetime | None = None,
             instagram_url: str | None = None, youtube_url: str | None = None,
             youtube_topic: str | None = None) -> dict[str, Any]:
    audit.check_person(actor)
    now = now or utcnow()
    candidates = DEFAULT_CANDIDATES if candidates is None else candidates
    if not 3 <= candidates <= 5:
        raise IngestError("CANDIDATES_OUT_OF_RANGE", "Ask for 3 to 5 suggestions.", 422)
    body = {"upload_id": upload_id, "title": title, "candidates": candidates,
            "rights": (vars(rights) | {"kind": type(rights).__name__})}
    link = None
    if youtube_topic is not None and (not youtube_url or not youtube_topic.strip() or not youtube_topic.isprintable()):
        raise IngestError("INVALID_SOURCE_TOPIC", "A topic requires a YouTube link and plain text.", 422)
    if youtube_url is not None:
        from factory.backend.discovery.local_original import youtube_id
        code = youtube_id(youtube_url)
        if instagram_url is not None or not code or isinstance(rights, ConfirmCurrent) or rights.rights_class == "UNKNOWN":
            raise IngestError("YOUTUBE_ORIGINAL_REQUIRED",
                              "Supply one clean YouTube video link and a new rights-cleared original.", 422)
        body["youtube_id"] = code
        if youtube_topic:
            body["youtube_topic"] = youtube_topic.strip()
        link = ("YOUTUBE", code, body.get("youtube_topic"))
    elif instagram_url is not None:
        from factory.backend.discovery.local_original import shortcode
        code = shortcode(instagram_url)
        if not code or isinstance(rights, ConfirmCurrent) or rights.rights_class == "UNKNOWN":
            raise IngestError("INSTAGRAM_ORIGINAL_REQUIRED",
                              "Supply a clean Instagram post or reel link and a new rights-cleared original.", 422)
        body["instagram_shortcode"] = code
        link = ("INSTAGRAM", code, None)
    body_sha = request_sha256(body)

    with engine.connect() as conn:
        replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
    if replayed is not None:
        return replayed
    manifest = _load(paths, account_id, upload_id)
    try:
        sha = _check_finalizable(manifest, ttl_s=staging_ttl_s, margin_s=finalize_margin_s, now=now)
    except IngestError:
        # A concurrent finalize may have committed (and marked the manifest) since the first check:
        # the database, not the manifest, decides between a replay and "already finalized".
        with engine.connect() as conn:
            replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
        if replayed is not None:
            return replayed
        raise
    with engine.connect() as conn:
        existing = _existing_source(conn, account_id, sha)
        if existing is None and link and link[0] == "YOUTUBE":
            from factory.backend.discovery.local_original import reject_linked_youtube
            # A concurrent finalize may have committed between the initial replay check and this read.
            try:
                reject_linked_youtube(conn, account_id, link[1])
            except IngestError:
                replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
                if replayed is not None:
                    return replayed
                raise

    if existing is None:
        if isinstance(rights, ConfirmCurrent):
            raise IngestError("NOTHING_TO_CONFIRM", "This file is new: give its rights attestation.", 422)
        snapshot = _activation_snapshot(engine, settings, account_id, now)
        try:
            run = _finalize_new(engine, paths, manifest, sha, rights, title, candidates, client_request_id,
                                body_sha, actor, now, snapshot, link=link)
        except SQLAlchemyError:
            raise IngestError("ACTIVATION_UNAVAILABLE", "Processing could not be scheduled; retry this request.", 503) from None
    else:
        if isinstance(rights, Attestation):
            # The "existing" source may be the one a concurrent finalize of this very upload just committed:
            # then this is a repeat of that upload (replay / already finalized), not a rights change.
            with engine.connect() as conn:
                replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
            if replayed is not None:
                return replayed
            raise IngestError("RIGHTS_CHANGE_NOT_AVAILABLE",
                              "This file is already in the Factory; confirm its current rights instead.",
                              artifact_id=existing["id"], current_rights=_current_rights(existing))
        if rights.expected_rights_version is None:
            raise IngestError("DUPLICATE", "This file is already in the Factory; confirm its current rights.",
                              artifact_id=existing["id"], current_rights=_current_rights(existing))
        snapshot = _activation_snapshot(engine, settings, account_id, now)
        try:
            run = _finalize_existing(engine, paths, manifest, existing, rights, title, candidates, client_request_id,
                                     body_sha, actor, now, snapshot)
        except SQLAlchemyError:
            raise IngestError("ACTIVATION_UNAVAILABLE", "Processing could not be scheduled; retry this request.", 503) from None

    manifest.state = UploadState.FINALIZED                      # best effort; the database decides
    manifest.finalized_run_id = run["id"]
    try:
        write_manifest(paths.manifest(account_id, upload_id), manifest)
    except OSError:
        pass
    return run


def activate_original(engine: Engine, paths: MediaPaths, *, settings: Settings, account_id: str, upload_id: str,
                      expected: str, request: str, rights: Attestation, provenance: dict[str, Any],
                      guard: Callable[[Connection], None]) -> dict[str, Any]:
    """An explicitly permitted original may only create a new source, never change existing rights."""
    now = utcnow()
    manifest = _load(paths, account_id, upload_id)
    sha = _check_finalizable(manifest, ttl_s=settings.staging_ttl_s, margin_s=settings.staging_finalize_margin_s, now=now)
    if sha != expected or not _same_file(paths.staged(account_id, upload_id), manifest.size, expected):
        raise IngestError("ORIGINAL_DIGEST_MISMATCH", "The original no longer matches its permission.")
    snapshot = _activation_snapshot(engine, settings, account_id, now)
    run = _finalize_new(engine, paths, manifest, sha, rights, None, DEFAULT_CANDIDATES, request,
                        provenance["permission"], "policy:permitted-original", now, snapshot,
                        guard=guard, provenance=provenance)
    manifest.state = UploadState.FINALIZED
    manifest.finalized_run_id = run["id"]
    try:
        write_manifest(paths.manifest(account_id, upload_id), manifest)
    except OSError:
        pass  # The committed run is authoritative, exactly as with a browser upload.
    return run


def _finalize_new(engine: Engine, paths: MediaPaths, manifest: Manifest, sha: str, rights: Attestation,
                  title: str | None, candidates: int, client_request_id: str, body_sha: str, actor: str,
                  now: datetime, config_snapshot: dict[str, Any], *,
                  guard: Callable[[Connection], None] | None = None,
                  provenance: dict[str, Any] | None = None,
                  link: tuple[str, str, str | None] | None = None) -> dict[str, Any]:
    account_id, upload_id = manifest.account_id, manifest.upload_id
    rel_path = paths.source_rel_path(upload_id, manifest.ext)
    # Resolve/create the confined source directory before resolving a missing child.
    # Concurrent mkdir can otherwise make Windows realpath retain an extended prefix.
    try:
        paths.resolve_rel(account_id, "src").mkdir(parents=True, exist_ok=True)
    except PermissionError:
        raise IngestError("FILE_LOCKED", "The file is locked by another program; try again.", 503) from None
    dst = paths.resolve_rel(account_id, rel_path)
    staged = paths.staged(account_id, upload_id)
    # 1. The file first (outside any transaction): staged -> src, never over an existing file.
    moved = False
    try:
        if staged.stat().st_size != manifest.size:
            raise IngestError("UPLOAD_CORRUPTED", "The received file changed on disk; upload it again.")
        dst.parent.mkdir(parents=True, exist_ok=True)
        move_no_overwrite(staged, dst)
        moved = True
    except FileNotFoundError:
        pass                    # already moved by an earlier or concurrent attempt of this upload: checked below
    except FileExistsError:
        # Only an attempt of this same upload writes this name; accept it only if it is this file.
        if not _same_file(dst, manifest.size, sha):
            raise IngestError("SOURCE_PATH_CONFLICT", "The source file could not be placed.") from None
        staged.unlink(missing_ok=True)
        moved = True
    except PermissionError:
        raise IngestError("FILE_LOCKED", "The file is locked by another program; try again.", 503) from None
    if not moved and not _same_file(dst, manifest.size, sha):
        raise IngestError("UPLOAD_DATA_MISSING", "The received file is missing; upload it again.")
    origin = check_import(paths, account_id, sha, dst)
    evidence = {"stem_origin": origin} if origin is not None else {}
    # 2. One short transaction.
    failure: IntegrityError | IngestError
    try:
        with write_transaction(engine) as conn:
            replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
            if replayed is not None:
                return replayed
            if guard is not None:
                guard(conn)
            if link:
                from factory.backend.discovery.local_original import associate
                provider, code, topic = link
                provenance = associate(conn, account_id, actor, provider, code, upload_id, now, topic)
            conn.execute(insert(_art).values(
                id=upload_id, account_id=account_id, pipeline_run_id=None, artifact_class="SOURCE_LOCAL",
                state="COMPLETE", producer_key=f"upload:{upload_id}", rel_path=rel_path, sha256=sha,
                size_bytes=manifest.size, time_domain="SOURCE",
                producer={"tool": "upload", "upload_id": upload_id, "staged_at": manifest.staged_at,
                          **(provenance or {}), **evidence},
                original_name=manifest.original_name, retention_class="KEEP_WITH_RUN",
                rights_class=rights.rights_class, rights_basis=rights.basis, rights_evidence_note=rights.evidence_note,
                rights_attested_by=actor, rights_attested_at=now, rights_version=1,
                created_at=now, updated_at=now, version=1))
            values = _run_values(account_id=account_id, upload_id=upload_id, source_id=upload_id,
                                 rights_class=rights.rights_class, rights_version=1, title=_title(manifest, title),
                                 candidates=candidates, client_request_id=client_request_id, body_sha=body_sha,
                                 actor=actor, now=now, config_snapshot=config_snapshot)
            _create_run_with_prepare_in(conn, values, now=now)
            audit.record(conn, actor=actor, action="rights.attested", entity_type="artifact", entity_id=upload_id,
                         detail={"class": rights.rights_class, "version": 1})
            audit.record(conn, actor=actor, action="pipeline_run.created", entity_type="pipeline_run",
                         entity_id=values["id"], detail={"source_artifact_id": upload_id, "upload_id": upload_id})
            return _run_dto(conn, _read_run(conn, values["id"]), duplicate_source=False, source_restored=False)
    except (IntegrityError, IngestError) as exc:
        failure = exc
    # 3. Restore a staging COPY for retry/rights confirmation. Never move/delete dst:
    # another finalize of this upload may commit after the ownership lookup below.
    # Unowned source copies remain recoverable and are handled by the existing TTL sweep.
    with engine.connect() as conn:
        owned = conn.execute(select(_art.c.id).where(_art.c.id == upload_id)).first() is not None
        winner = _existing_source(conn, account_id, sha)
    if not owned:
        _return_to_staging(dst, staged)
    if isinstance(failure, IngestError):
        raise failure
    with engine.connect() as conn:
        replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
    if replayed is not None:
        return replayed
    if winner is not None and winner["id"] != upload_id:
        raise IngestError("DUPLICATE", "This file is already in the Factory; confirm its current rights.",
                          artifact_id=winner["id"], current_rights=_current_rights(winner))
    raise failure


def _return_to_staging(dst: Path, staged: Path) -> None:
    """Best-effort atomic copy; never remove bytes a concurrent winner may own."""
    temporary = dst.with_name(f"{new_ulid()}.restore")
    try:
        with dst.open("rb") as source, temporary.open("xb") as target:
            shutil.copyfileobj(source, target)
            target.flush()
            os.fsync(target.fileno())
        move_no_overwrite(temporary, staged)
    except OSError:
        pass                                        # dst remains intact for retry or the existing TTL sweep
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass                                    # never mask the original refusal with cleanup failure


def _finalize_existing(engine: Engine, paths: MediaPaths, manifest: Manifest, source: dict[str, Any],
                       confirm: ConfirmCurrent, title: str | None, candidates: int, client_request_id: str,
                       body_sha: str, actor: str, now: datetime, config_snapshot: dict[str, Any]) -> dict[str, Any]:
    account_id, upload_id = manifest.account_id, manifest.upload_id
    if confirm.expected_rights_version is None:
        # Plan §4: a confirmation must name the attestation version it was shown.
        raise IngestError("DUPLICATE", "This file is already in the Factory; confirm its current rights.",
                          artifact_id=source["id"], current_rights=_current_rights(source))
    src_path = paths.resolve_rel(account_id, source["rel_path"])
    staged = paths.staged(account_id, upload_id)
    restored = False
    # G5: the source row is COMPLETE but its file is gone -> these identical bytes restore it.
    if not src_path.exists():
        try:
            if staged.stat().st_size != source["size_bytes"]:
                raise IngestError("SOURCE_MISSING", "The stored source file is missing; upload it again.")
            src_path.parent.mkdir(parents=True, exist_ok=True)
            move_no_overwrite(staged, src_path)
            restored = True
            manifest.extra["restored_source"] = source["id"]  # lets a retry recognise its own restore
            try:
                write_manifest(paths.manifest(account_id, upload_id), manifest)
            except OSError:
                pass
        except (FileExistsError, FileNotFoundError):
            pass                             # restored concurrently, or nothing staged to restore: checked below
        except PermissionError:
            raise IngestError("FILE_LOCKED", "The file is locked by another program; try again.", 503) from None
        if restored:
            try:                                             # audit at once; the run transaction re-checks below
                with write_transaction(engine) as conn:
                    _audit_restore(conn, source, upload_id, actor)
            except Exception:  # noqa: BLE001 - the restore is audited again with the run if this fails
                pass
    if not src_path.is_file():
        raise IngestError("SOURCE_MISSING", "The stored source file is missing; upload it again.")
    if src_path.stat().st_size != source["size_bytes"]:
        raise IngestError("SOURCE_CORRUPTED", "The stored source file does not match its record.")
    # Before this upload's copy is discarded, the stored file must be the recorded bytes (sha256 is the
    # identity). A file that came from this upload's staged copy (now or in an earlier attempt) is.
    restored_earlier = not restored and manifest.extra.get("restored_source") == source["id"]
    if not (restored or restored_earlier) and sha256_file(src_path) != source["sha256"]:
        raise IngestError("SOURCE_CORRUPTED", "The stored source file does not match its record.")

    with write_transaction(engine) as conn:
        replayed = _replay(conn, account_id, client_request_id, body_sha, upload_id)
        if replayed is not None:
            return replayed
        retain_current(conn, account_id, source["id"], confirm.expected_rights_version)
        changed = conn.execute(
            update(_art).where(_art.c.id == source["id"], _art.c.state == "COMPLETE",
                               _art.c.rights_version == confirm.expected_rights_version)
            .values(rights_version=_art.c.rights_version + 1, rights_attested_by=actor, rights_attested_at=now,
                    updated_at=now)).rowcount
        current = conn.execute(select(_art).where(_art.c.id == source["id"])).mappings().one()
        if changed != 1:
            if current["state"] != "COMPLETE":
                raise IngestError("SOURCE_MISSING", "The stored source is no longer available; upload it again.")
            raise IngestError("RIGHTS_VERSION_CONFLICT", "The rights changed since they were shown; review them again.",
                              artifact_id=source["id"], current_rights=_current_rights(dict(current)))
        if restored or restored_earlier:
            _audit_restore(conn, source, upload_id, actor)
        values = _run_values(account_id=account_id, upload_id=upload_id, source_id=source["id"],
                             rights_class=current["rights_class"], rights_version=current["rights_version"],
                             title=_title(manifest, title), candidates=candidates,
                             client_request_id=client_request_id, body_sha=body_sha, actor=actor, now=now,
                             config_snapshot=config_snapshot)
        _create_run_with_prepare_in(conn, values, now=now)
        audit.record(conn, actor=actor, action="rights.confirmed", entity_type="artifact", entity_id=source["id"],
                     detail={"previous_version": confirm.expected_rights_version,
                             "version": current["rights_version"], "upload_id": upload_id})
        audit.record(conn, actor=actor, action="pipeline_run.created", entity_type="pipeline_run",
                     entity_id=values["id"], detail={"source_artifact_id": source["id"], "upload_id": upload_id})
        run = _run_dto(conn, _read_run(conn, values["id"]), duplicate_source=True,
                       source_restored=restored or restored_earlier)
    try:
        staged.unlink(missing_ok=True)                       # only the committing request deletes the duplicate bytes
    except OSError:
        pass                                                 # committed; a leftover copy is swept with the staging TTL
    return run


def _audit_restore(conn: Connection, source: dict[str, Any], upload_id: str, actor: str) -> None:
    """One ``source.restored`` row per (source, upload), however many attempts it took."""
    done = conn.execute(select(AuditLog.detail).where(AuditLog.action == "source.restored",
                                                      AuditLog.entity_id == source["id"])).scalars().all()
    if any((d or {}).get("upload_id") == upload_id for d in done):
        return
    audit.record(conn, actor=actor, action="source.restored", entity_type="artifact", entity_id=source["id"],
                 detail={"upload_id": upload_id, "sha256": source["sha256"], "size_bytes": source["size_bytes"]})
