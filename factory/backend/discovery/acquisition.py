"""Fetch only owner-supplied originals associated with retained Discovery matches.

The operator controls a local per-profile allowlist. No URLs from search, web
requests, metadata, or job payloads are passed to the HTTP client.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
import time
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.core.ids import utcnow
from factory.backend.database.models import Account, DiscoveryEvent, DiscoveryProfile, DiscoveryRun, Job, PipelineRun, Source
from factory.backend.jobs import fence
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import ingest
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobCancelled

STAGE = "discovery.original"
MAX_BYTES = 2 * 1024**3


class _ReviewRange(BaseModel):
    """Optional speech-only production rule. It has no publication authority."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    min_seconds: int = Field(strict=True, ge=1, le=180)
    max_seconds: int = Field(strict=True, ge=1, le=180)
    topic_words: list[str] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def _valid_range(self):
        if self.min_seconds > self.max_seconds:
            raise ValueError("Invalid target duration")
        return self

    @field_validator("topic_words")
    @classmethod
    def _single_words(cls, words):
        if not all(word.isalnum() and len(word) <= 64 for word in words):
            raise ValueError("Provide separate words")
        return words


class ReviewClip(_ReviewRange):
    version: Literal[1]


class CaptionedReviewClip(_ReviewRange):
    """Only this explicit permission enables the existing frozen caption preset."""

    version: Literal[2]
    captions: Literal["PRESET"]


class Permission(BaseModel):
    """One explicit permission per original, including the immutable file characteristics."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    external_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{11}$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(strict=True, gt=0, le=MAX_BYTES)
    max_seconds: int = Field(strict=True, gt=0, le=14400)
    expires_at: AwareDatetime
    rights_class: Literal["OWN", "PARTNER", "LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS"]
    basis: str = Field(min_length=1, max_length=1000)
    evidence: str = Field(min_length=1, max_length=1000)
    use: Literal["CLIP_ONLY"]
    review_clip: ReviewClip | CaptionedReviewClip | None = None


class Mirror(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    account_id: str
    profile_id: str
    profile_version: int = Field(strict=True, gt=0)
    origin: str = Field(max_length=250)
    originals: list[Permission] = Field(max_length=100)

    @field_validator("originals", mode="before")
    @classmethod
    def _only_unambiguous_permissions(cls, values):
        if not isinstance(values, list) or len(values) > 100:
            raise ValueError("Invalid original list")
        counts = Counter(str(v.get("external_id", "")).strip() for v in values if isinstance(v, dict))
        approved = []
        for value in values:
            try:
                item = Permission.model_validate(value)
            except ValidationError:
                continue
            if counts[item.external_id] == 1:
                approved.append(item)
        return approved


def valid_origin(settings, origin: str) -> bool:
    # A local administrator supplies only the origin. Media is addressed by
    # its digest. No userinfo, query, path, redirects or inherited proxies.
    url = urlsplit(origin)
    if not url.hostname or url.username is not None or url.password is not None:
        return False
    host = url.hostname
    port = f":{url.port}" if url.port else ""
    if origin != f"{url.scheme}://{host}{port}" or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", host):
        return False
    local = host == "127.0.0.1" and url.scheme == "http" and (url.port or 0) >= 1024
    if not local and (url.scheme != "https" or settings.youtube_fixture_file is not None
                      or any(host == d or host.endswith("." + d) for d in
                             ("youtube.com", "youtu.be", "googlevideo.com", "youtube-nocookie.com"))):
        return False
    return True


def _mirror(settings, account: str, profile: str, revision: int) -> Mirror | None:
    root = settings.data_dir / "permitted-originals"
    src = root / account / (profile + ".json")
    try:
        if not src.is_file() or src.stat().st_size > 512_000 or not src.resolve().is_relative_to(root.resolve()):
            return None
        cfg = Mirror.model_validate_json(src.read_bytes())
        if (cfg.account_id, cfg.profile_id, cfg.profile_version) != (account, profile, revision):
            return None
        return cfg if valid_origin(settings, cfg.origin) else None
    except (OSError, ValueError, RuntimeError, OverflowError):
        return None


def _fingerprint(cfg: Mirror, item: Permission) -> str:
    return ingest.request_sha256({"origin": cfg.origin, "version": cfg.profile_version,
                                  "item": item.model_dump(mode="json", exclude_none=True)})


def schedule(conn, settings, run_id: str, now: datetime, *, only: str | None = None):
    """Same transaction as Discovery completion, at most one job per permission."""
    run = conn.execute(select(DiscoveryRun.__table__).where(DiscoveryRun.id == run_id)).one()
    cfg = _mirror(settings, run.account_id, run.profile_id, run.profile_version)
    if not cfg or run.state != "COMPLETED" or run.provider != "YOUTUBE" or run.intent != "CLIP_SOURCE":
        return
    matches = dict(conn.execute(select(Source.external_id, Source.id).join(
        DiscoveryEvent, DiscoveryEvent.source_id == Source.id).where(
        DiscoveryEvent.run_id == run.id, DiscoveryEvent.account_id == run.account_id,
        DiscoveryEvent.status == "KEPT", Source.provider == run.provider,
        Source.metadata_state == "AVAILABLE", Source.refresh_due_at > now)).all())
    for item in cfg.originals:
        if only is not None and only != item.external_id:
            continue
        if item.external_id not in matches or item.expires_at <= now:
            continue
        identity = {"account_id": run.account_id, "profile_id": run.profile_id,
                    "source_id": matches[item.external_id], "permission": _fingerprint(cfg, item)}
        result = enqueue_in(conn, JobSpec(STAGE, ResourceClass.NET,
                                 {**identity, "run_id": run.id, "profile_version": run.profile_version,
                                  "external_id": item.external_id, "sha256": item.sha256},
                                 idempotency_key=ingest.request_sha256({"stage": STAGE, **identity}),
                                 account_id=run.account_id, max_attempts=3), now=now)
        if only is not None:
            return result


def _permit(conn, ctx, stage=STAGE):
    p = ctx.payload
    if not fence.holds(conn, ctx.lease.job_id, ctx.lease.token):
        raise JobCancelled("Original transfer superseded")
    if not conn.execute(select(Job.id).where(Job.id == ctx.lease.job_id, Job.lease_expires_at > utcnow())).first():
        raise JobCancelled("Original transfer lease expired")
    row = conn.execute(select(DiscoveryRun.data_origin).select_from(DiscoveryRun)
        .join(DiscoveryEvent, DiscoveryEvent.run_id == DiscoveryRun.id)
        .join(DiscoveryProfile, DiscoveryProfile.id == DiscoveryRun.profile_id)
        .join(Account, Account.id == DiscoveryRun.account_id)
        .join(Source, Source.id == DiscoveryEvent.source_id)
        .join(Job, Job.account_id == Account.id)
        .where(Job.id == ctx.lease.job_id, Job.stage == stage, Job.state == "RUNNING",
               Account.id == p["account_id"], Account.status == "ACTIVE",
               DiscoveryRun.id == p["run_id"], DiscoveryRun.state == "COMPLETED",
               DiscoveryRun.provider == "YOUTUBE", DiscoveryRun.intent == "CLIP_SOURCE",
               DiscoveryRun.profile_version == p["profile_version"],
               DiscoveryProfile.account_id == Account.id, DiscoveryProfile.id == p["profile_id"],
               DiscoveryProfile.version == p["profile_version"], DiscoveryProfile.status == "ACTIVE",
               DiscoveryEvent.account_id == Account.id, DiscoveryEvent.status == "KEPT",
               Source.id == p["source_id"], Source.external_id == p["external_id"], Source.provider == "YOUTUBE",
               Source.metadata_state == "AVAILABLE", Source.refresh_due_at > utcnow())).first()
    cfg = _mirror(ctx.settings, p["account_id"], p["profile_id"], p["profile_version"])
    if cfg and row and (row.data_origin == "FIXTURE") == (ctx.settings.youtube_fixture_file is not None):
        for item in cfg.originals:
            if (item.external_id == p["external_id"] and item.sha256 == p["sha256"]
                    and item.expires_at > utcnow() and _fingerprint(cfg, item) == p["permission"]):
                return cfg, item
    raise PermanentJobError("ORIGINAL_PERMISSION_CHANGED")


def _probe(ctx, path: Path, limit: int) -> None:
    tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        raise PermanentJobError("ORIGINAL_FFPROBE_REQUIRED")
    result = ffmpeg.run(tools.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-select_streams", "v:0",
        "-show_entries", "stream=codec_type,duration:format=duration", "-of", "json", str(path),
    ], timeout=30, cancel=ctx.cancel)
    ctx.check_cancelled()
    try:
        info = json.loads(result.stdout)
        track = info["streams"][0]
        if not result.ok or track["codec_type"] != "video":
            raise ValueError
        times = [float(info["format"]["duration"]), float(track["duration"])]
    except (IndexError, ValueError, KeyError, TypeError):
        raise PermanentJobError("ORIGINAL_INVALID_VIDEO") from None
    if not all(math.isfinite(v) and 0 < v <= limit for v in times):
        raise PermanentJobError("ORIGINAL_DURATION_LIMIT")


def _stream(ctx, cfg, item, writer) -> None:
    started = time.monotonic()
    url = f"{cfg.origin}/{item.sha256}.mp4"
    with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as res:
            if res.status_code in (408, 429) or 500 <= res.status_code < 600:
                raise TransientJobError("ORIGINAL_TEMPORARILY_UNAVAILABLE")
            if res.status_code != 200:
                raise PermanentJobError("ORIGINAL_NOT_AVAILABLE")
            if (res.headers.get("content-length") != str(item.size) or
                    res.headers.get("content-encoding", "identity") != "identity"):
                raise PermanentJobError("ORIGINAL_SIZE_MISMATCH")
            for block in res.iter_raw(chunk_size=512 * 1024):
                ctx.check_cancelled()
                if time.monotonic() - started > 900:
                    raise TransientJobError("ORIGINAL_TIMEOUT")
                writer.write(block)
                ctx.report_progress(counters={"bytes": writer.size, "total_bytes": item.size})


def acquire(ctx) -> dict:
    p, engine, settings = ctx.payload, ctx.engine, ctx.settings
    from factory.backend.discovery.local_original import linked_artifact_id
    account = p["account_id"]
    request = "original-" + ctx.lease.job_id
    ctx.check_cancelled()
    with engine.connect() as conn:
        done = conn.execute(select(PipelineRun.id, PipelineRun.source_artifact_id).where(
            PipelineRun.account_id == account, PipelineRun.client_request_id == request,
            PipelineRun.client_request_sha256 == p["permission"])).first()
        if done:
            return {"pipeline_id": done.id, "artifact_id": done.source_artifact_id, "sha256": p["sha256"]}
        cfg, item = _permit(conn, ctx)
        if linked_artifact_id(conn, account, p["source_id"]):
            return {"duplicate": True, "sha256": item.sha256}
    if ingest.duplicate_info(engine, account, item.sha256):
        return {"duplicate": True, "sha256": item.sha256}
    paths = MediaPaths(settings.media_dir)
    try:
        uid = ingest.reserve(paths, account_id=account, size=item.size, name=item.external_id + ".mp4",
                             max_bytes=min(MAX_BYTES, settings.upload_max_bytes),
                             disk_critical_gb=settings.disk_critical_gb, staging_ttl_s=settings.staging_ttl_s)["upload_id"]
        writer = ingest.begin_stage(paths, account_id=account, upload_id=uid, content_length=item.size)
        try:
            _stream(ctx, cfg, item, writer)
        except BaseException:
            ingest.abort_stage(paths, writer, account_id=account, upload_id=uid, reason="Original transfer stopped")
            raise
        received = ingest.complete_stage(engine, paths, writer, account_id=account, upload_id=uid)
        if received["sha256"] != item.sha256:
            ingest.cancel(engine, paths, account_id=account, upload_id=uid)
            raise PermanentJobError("ORIGINAL_DIGEST_MISMATCH")
        try:
            _probe(ctx, paths.staged(account, uid), item.max_seconds)
        except (PermanentJobError, JobCancelled):
            ingest.cancel(engine, paths, account_id=account, upload_id=uid)
            raise
        ctx.check_cancelled()
        original = {"tool": "permitted-original-v1", "use": item.use, "profile_version": p["profile_version"],
                    "profile_id": p["profile_id"], "expires_at": item.expires_at.isoformat(),
                    "source_id": p["source_id"], "discovery_run_id": p["run_id"],
                    "permission": p["permission"], "job_id": ctx.lease.job_id, "external_id": item.external_id}
        if item.review_clip:
            original["review_clip"] = item.review_clip.model_dump(mode="json")
        rights = ingest.check_attestation(item.rights_class, item.basis, item.evidence)

        def guard(conn):
            try:
                ctx.check_cancelled()
                _permit(conn, ctx)
                if linked_artifact_id(conn, account, p["source_id"]):
                    raise ingest.IngestError("DUPLICATE", "This source was already supplied.")
            except (JobCancelled, PermanentJobError):
                raise ingest.IngestError("ORIGINAL_PERMISSION_CHANGED", "Approval or job ownership changed.") from None

        # A combined desktop session checks only the small CPU ASR pin. Reserve the GPU for Daily.
        speech = settings.model_copy(update={"gpu_enabled": False}) if settings.desktop_discovery_only else settings
        run = ingest.activate_original(engine, paths, settings=speech, account_id=account, upload_id=uid,
                                       expected=item.sha256, request=request, rights=rights,
                                       provenance=original, guard=guard)
        return {"pipeline_id": run["id"], "artifact_id": run["source_artifact_id"], "sha256": item.sha256}
    except ingest.IngestError as exc:
        if exc.code == "DUPLICATE":
            return {"duplicate": True, "sha256": item.sha256}
        error = TransientJobError if exc.status == 503 else PermanentJobError
        raise error(exc.code) from None
    except httpx.TransportError:
        raise TransientJobError("ORIGINAL_CONNECTION_LOST") from None
    except (OSError, httpx.HTTPError):
        raise PermanentJobError("ORIGINAL_TRANSFER_FAILED") from None


def attach_transfers(conn, account_id: str, run: dict, kept: list[dict]) -> None:
    """Only show jobs for the same account, profile revision and retained source."""
    if not kept or not run.get("finished_at"):
        return
    by_id = {i["source"]["id"]: i for i in kept}
    jobs = conn.execute(select(Job.id, Job.payload, Job.state, Job.result, Job.last_error)
                        .where(Job.account_id == account_id, Job.stage == STAGE,
                               ((Job.created_at <= datetime.fromisoformat(run["finished_at"])) |
                                (Job.payload["run_id"].as_string() == run["id"])),
                               Job.payload["profile_id"].as_string() == run["profile_id"],
                               Job.payload["profile_version"].as_integer() == run["profile_version"],
                               Job.payload["source_id"].as_string().in_(by_id))
                        .order_by(Job.created_at.desc(), Job.id.desc()))
    for job in jobs:
        item = by_id[job.payload["source_id"]]
        if "original" in item:
            continue
        result = job.result or {}
        code = next((token for token in ("ORIGINAL_PERMISSION_CHANGED", "ORIGINAL_DIGEST_MISMATCH",
                     "ORIGINAL_SIZE_MISMATCH", "ORIGINAL_DURATION_LIMIT", "ORIGINAL_INVALID_VIDEO",
                     "ORIGINAL_CONNECTION_LOST", "ORIGINAL_NOT_AVAILABLE", "DISK_CRITICAL", "DISK_INSUFFICIENT",
                     "MODEL_NOT_PREPARED", "ORIGINAL_FFPROBE_REQUIRED") if token in (job.last_error or "")), None)
        item["original"] = {"job_id": job.id, "state": job.state, "sha256": job.payload["sha256"],
                            "pipeline_id": result.get("pipeline_id"), "duplicate": bool(result.get("duplicate")),
                            "error_code": code, "discovery_run_id": job.payload["run_id"]}
    # Resolve automatic work in one account-scoped query, including the gap before QA.
    linked = {x["original"]["pipeline_id"]: x["original"] for x in kept
              if x.get("original", {}).get("pipeline_id")}
    if not linked:
        return
    from factory.backend.database.models import Artifact, ContentItem
    from factory.backend.discovery.production import STAGE as REVIEW_STAGE
    from sqlalchemy import and_

    pending = conn.execute(select(PipelineRun.id, PipelineRun.state, Job.id.label("job_id"),
                                  Job.state.label("job_state"), Job.result, ContentItem.current_edit_version_id)
        .join(Artifact, Artifact.id == PipelineRun.source_artifact_id)
        .outerjoin(Job, and_(Job.pipeline_id == PipelineRun.id, Job.stage == REVIEW_STAGE, Job.account_id == account_id))
        .outerjoin(ContentItem, and_(ContentItem.id == Job.result["clip_id"].as_string(),
                                    ContentItem.pipeline_run_id == PipelineRun.id, ContentItem.account_id == account_id))
        .where(PipelineRun.account_id == account_id, PipelineRun.id.in_(linked),
               Artifact.account_id == account_id, Artifact.producer["review_clip"].as_string().is_not(None)))
    for row in pending:
        result = row.result or {}
        state = "PROCESSING"
        clip = result.get("clip_id")
        if row.job_state == "COMPLETED":
            if clip and result.get("edit_id") and row.current_edit_version_id == result["edit_id"]:
                state = "RENDER_REQUESTED"
            else:
                state = "MANUAL"
        elif row.job_state in ("FAILED", "CANCELLED", "DEAD_LETTER") or row.state in ("FAILED", "CANCELLED"):
            state = "BLOCKED"
        linked[row.id]["production"] = {"state": state, "job_id": row.job_id,
                                        "clip_id": clip if state == "RENDER_REQUESTED" else None}
