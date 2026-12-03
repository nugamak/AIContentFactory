"""Account-scoped job admission and generated artifact publication for Mark."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from factory.backend.avatar import authored_rigs
from factory.backend.avatar.audio import pcm
from factory.backend.avatar.runtime import PROFILES, REVISION, RIG, STAGE, VRAM_MB, code_digest, verify_model, verify_python
from factory.backend.core import ffmpeg
from factory.backend.core.atomic import move_no_overwrite, sha256_file
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job
from factory.backend.jobs.queue import JobSpec, LeaseLost, enqueue_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import prepare, quality
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.services import audit
from factory.backend.workers.handlers import register

_jobs, _artifacts = Job.__table__, Artifact.__table__
_characters, _references = CreativeVersion.__table__, CreativeReference.__table__


class AvatarError(ValueError):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code, self.status = code, status


class Generation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    character_id: UUID
    character_version: int = Field(ge=1)
    audio_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    seconds: Literal[5, 15]
    profile: Literal["standard", "economy"]
    expression: Literal["natural", "subtle"]
    rights: Literal["OWN", "LICENSED"]
    rights_basis: str = Field(min_length=1, max_length=400)
    rights_confirmed: Literal[True]


def readiness(settings, *, hashes=False):
    if not settings.gpu_enabled:
        raise ValueError("AVATAR_GPU_DISABLED")
    verify_python(settings.avatar_python, settings.avatar_python_sha256, hashes=hashes)
    verify_model(settings.avatar_model_dir, hashes=hashes)


def eligible_character(payload):
    return payload.get("person") == "fictional" and not any(
        ref.get("role") == "voice" or ref.get("depicts_real_person") for ref in payload.get("references", [])
    )


def characters(conn, account):
    rows = conn.execute(select(_characters).where(
        _characters.c.account_id == account, _characters.c.kind == "character")
        .order_by(_characters.c.document_id, _characters.c.version.desc())).mappings()
    result = {}
    for row in rows:
        payload = row["payload"]
        if eligible_character(payload) and row["digest"] == hash_payload(payload):
            choice = result.setdefault(row["document_id"], {"id": row["document_id"], "name": payload["name"], "versions": []})
            choice["versions"].append(row["version"])
            choice.setdefault("rigs", {})[row["version"]] = payload.get("avatar_rig", RIG)
            if payload.get("avatar_voice"):
                choice.setdefault("voices", {})[row["version"]] = payload["avatar_voice"]
    return list(result.values())


def character_revision(conn, account, identity, version):
    row = conn.execute(select(_characters).where(
        _characters.c.account_id == account, _characters.c.kind == "character",
        _characters.c.document_id == identity, _characters.c.version == version)).mappings().one_or_none()
    if row is None:
        raise AvatarError("AVATAR_CHARACTER_NOT_FOUND", 404)
    if not eligible_character(row["payload"]):
        raise AvatarError("AVATAR_FICTIONAL_CHARACTER_REQUIRED", 422)
    if row["digest"] != hash_payload(row["payload"]):
        raise AvatarError("AVATAR_CHARACTER_CHANGED")
    return row


def _audio(conn, account, sha, seconds):
    row = conn.execute(select(_references).where(
        _references.c.account_id == account, _references.c.digest == sha)).mappings().one_or_none()
    if row is None or row["media_type"] != "audio/wav":
        raise AvatarError("AVATAR_AUDIO_NOT_FOUND", 404)
    if hashlib.sha256(row["data"]).hexdigest() != sha:
        raise AvatarError("AVATAR_AUDIO_CHANGED")
    try:
        pcm(row["data"], seconds)
    except ValueError as exc:
        raise AvatarError("AVATAR_WAV_INVALID", 422) from exc
    return row["data"]


def _rig_recipe(character):
    rig = character["payload"].get("avatar_rig", RIG)
    if rig == RIG:
        return {"rig": RIG, "worker_sha256": code_digest()}
    if rig != authored_rigs.TAVI:
        raise AvatarError("AVATAR_RIG_CHANGED")
    try:
        authored_rigs.tavi_assets()
    except (ValueError, OSError) as exc:
        raise AvatarError("AVATAR_RIG_CHANGED") from exc
    return {"rig": rig, "rig_sha256": authored_rigs.GEOMETRY_SHA,
            "map_sha256": authored_rigs.MAPPING_SHA,
            "worker_sha256": authored_rigs.tavi_worker_digest(code_digest())}


def enqueue(engine, settings, account, request: Generation):
    try:
        readiness(settings, hashes=True)
    except (OSError, ValueError) as exc:
        raise AvatarError(str(exc) if isinstance(exc, ValueError) else "AVATAR_MODEL_UNREADABLE", 503) from exc
    body = request.model_dump(mode="json")
    body["rights_basis"] = body["rights_basis"].strip()
    if not body["rights_basis"]:
        raise AvatarError("AVATAR_RIGHTS_REQUIRED", 422)
    with write_transaction(engine) as conn:
        character = character_revision(conn, account, body["character_id"], body["character_version"])
        _audio(conn, account, body["audio_sha256"], body["seconds"])
        recipe = {
            **body, "character_sha256": character["digest"], "character_name": character["payload"]["name"],
            "account": account, "model": REVISION, **_rig_recipe(character),
            "python_sha256": settings.avatar_python_sha256,
        }
        receipt = enqueue_in(conn, JobSpec(stage=STAGE, resource_class=ResourceClass.GPU,
            idempotency_key=f"{STAGE}:{hash_payload(recipe)}", account_id=account,
            payload=recipe, est_vram_mb=VRAM_MB, max_attempts=2))
    return {"job_id": receipt.job_id, "replayed": not receipt.created}


def job(conn, account, job_id):
    row = conn.execute(select(_jobs).where(
        _jobs.c.id == job_id, _jobs.c.account_id == account, _jobs.c.stage == STAGE)).mappings().one_or_none()
    if row is None:
        raise AvatarError("AVATAR_JOB_NOT_FOUND", 404)
    return row


def artifact(conn, account, job_id):
    return conn.execute(select(_artifacts).where(
        _artifacts.c.id == job_id, _artifacts.c.account_id == account,
        _artifacts.c.artifact_class == "SOURCE_LOCAL", _artifacts.c.state == "COMPLETE")).mappings().one_or_none()


def file_verified(paths, account, source):
    path = paths.resolve_rel(account, source["rel_path"])
    try:
        good = path.is_file() and path.stat().st_size == source["size_bytes"] and sha256_file(path) == source["sha256"]
    except OSError:
        good = False
    if not good:
        raise AvatarError("AVATAR_ARTIFACT_CHANGED")
    return path


def completed(conn, account, job_id):
    run = job(conn, account, job_id)
    source = artifact(conn, account, job_id)
    recipe = run["payload"]
    result = run["result"] or {}
    if (run["state"] != "COMPLETED" or source is None or result.get("sha256") != source["sha256"]
            or source["producer"].get("recipe_sha256") != hash_payload(recipe)):
        raise AvatarError("AVATAR_JOB_NOT_READY")
    return run, source


def summary(conn, account, row):
    data = row["payload"]
    result = row["result"] if row["state"] == "COMPLETED" else None
    existing = None if result is None else conn.scalar(select(Artifact.id).where(
        Artifact.id == row["id"], Artifact.account_id == account, Artifact.state == "COMPLETE"))
    error = row["last_error"] or ""
    public_error = next((code for code in (
        "AVATAR_MODEL_MISSING", "AVATAR_MODEL_CHANGED", "AVATAR_RUNTIME_REQUIRED", "AVATAR_RUNTIME_CHANGED",
        "AVATAR_ARTIFACT_CHANGED", "AVATAR_CUDA_UNAVAILABLE", "AVATAR_CUDA_PARTITION_CHANGED",
        "AVATAR_WAV_INVALID", "AVATAR_AUDIO_SILENT", "AVATAR_RENDER_FAILED", "AVATAR_OUTPUT_INVALID",
        "AVATAR_EXECUTION_CHANGED", "AVATAR_RIG_CHANGED", "AVATAR_NO_MOTION", "VRAM_LOW") if code in error), None)
    return {"id":row["id"],"state":row["state"],"attempt":row["attempts"],"character":data["character_name"],
            "seconds":data["seconds"],"profile":data["profile"],"sha256":result.get("sha256") if existing else None,
            "metrics":result.get("metrics") if existing else None,"error":public_error}


def _fence(conn, ctx):
    now = utcnow()
    current = conn.scalar(select(_jobs.c.id).where(
        _jobs.c.id == ctx.lease.job_id, _jobs.c.lease_token == ctx.lease.token,
        _jobs.c.account_id == ctx.payload["account"], _jobs.c.stage == STAGE,
        _jobs.c.state == "RUNNING", _jobs.c.lease_expires_at > now))
    if current is None:
        raise LeaseLost(ctx.lease.job_id)


def _validate_recipe(conn, recipe, account):
    if (recipe["account"] != account or recipe["model"] != REVISION or recipe["rights_confirmed"] is not True):
        raise AvatarError("AVATAR_EXECUTION_CHANGED")
    character = character_revision(conn, account, recipe["character_id"], recipe["character_version"])
    if any(recipe.get(key) != value for key, value in _rig_recipe(character).items()):
        raise AvatarError("AVATAR_EXECUTION_CHANGED")
    if character["digest"] != recipe["character_sha256"] or character["payload"]["name"] != recipe["character_name"]:
        raise AvatarError("AVATAR_CHARACTER_CHANGED")
    return _audio(conn, account, recipe["audio_sha256"], recipe["seconds"])


def _probe(ctx, tools, path, recipe):
    try:
        probe = prepare._probe(tools, path)
        media = prepare.media_info_from_probe(probe)
        width, height, _fps = PROFILES[recipe["profile"]]
        expected = {"width":width,"height":height,"fps":30,"video_codec":"h264","audio_codec":"aac"}
        reasons, _metrics = quality.media_checks(probe, expected, recipe["seconds"]*1_000_000, path=path,
            ffmpeg=lambda args: ffmpeg.run(tools.ffmpeg, args, timeout=60, cancel=ctx.cancel))
        ctx.check_cancelled()
        if reasons or media["duration_us"] != recipe["seconds"]*1_000_000:
            raise AvatarError("AVATAR_OUTPUT_INVALID")
    except (prepare.PrepareFailed, ValueError) as exc:
        raise AvatarError("AVATAR_OUTPUT_INVALID") from exc
    return media


def _render(ctx, directory, source, recipe):
    settings = ctx.settings
    readiness(settings, hashes=True)
    if recipe["python_sha256"] != settings.avatar_python_sha256:
        raise AvatarError("AVATAR_EXECUTION_CHANGED")
    if not settings.avatar_model_dir:
        raise AvatarError("AVATAR_MODEL_MISSING")
    tools = ffmpeg.locate(settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        raise AvatarError("FFMPEG_MISSING")
    directory.mkdir(parents=True, exist_ok=False)
    wav = directory/"input.wav"
    wav.write_bytes(source)
    script = "execute_tavi.py" if recipe["rig"] == authored_rigs.TAVI else "execute.py"
    argv = ["-I", "-B", str(Path(__file__).with_name(script)), "--model", str(settings.avatar_model_dir),
            "--input", str(wav), "--ffmpeg", str(tools.ffmpeg), "--seconds", str(recipe["seconds"]),
            "--profile", recipe["profile"], "--expression", recipe["expression"], "--recipe-sha256", hash_payload(recipe)]
    keys = ("SystemRoot","WINDIR","COMSPEC","PATH","PATHEXT","LOCALAPPDATA","TEMP","TMP","HOME","USERPROFILE","LD_LIBRARY_PATH")
    env = {key:os.environ[key] for key in keys if key in os.environ}
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HTTP_PROXY="http://127.0.0.1:9",
               HTTPS_PROXY="http://127.0.0.1:9")
    with ctx.gpu():
        ctx.check_cancelled()
        result = ffmpeg.run(settings.avatar_python, argv, cwd=directory, timeout=150.0, cancel=ctx.cancel, env=env)
        ctx.check_cancelled()
    if result.returncode == ffmpeg.TIMEOUT_RC:
        raise TransientJobError("AVATAR_RENDER_TIMEOUT")
    if not result.ok:
        reasons = ("AVATAR_CUDA_UNAVAILABLE","AVATAR_CUDA_PARTITION_CHANGED","AVATAR_AUDIO_SILENT","AVATAR_NO_MOTION")
        raise AvatarError(next((k for k in reasons if k in result.stderr),"AVATAR_RENDER_FAILED"))
    try:
        metrics = json.loads(result.stdout.splitlines()[-1])
        if metrics["cuda_heavy"] is not True or metrics["output_frames"] != recipe["seconds"] * 30:
            raise ValueError("Incomplete avatar receipt")
        if recipe["rig"] == authored_rigs.TAVI and any(metrics.get(key) != recipe[key]
                                                       for key in ("rig", "rig_sha256", "map_sha256")):
            raise ValueError("Wrong authored rig receipt")
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise AvatarError("AVATAR_OUTPUT_INVALID") from exc
    path = directory/"avatar.mp4"
    return path, _probe(ctx, tools, path, recipe), metrics


@register(STAGE)
def worker(ctx):
    """The queue owns recovery and cancellation, and the same GPU lock covers the child."""
    recipe = ctx.payload
    account, job_id = recipe["account"], ctx.lease.job_id
    paths = MediaPaths(ctx.settings.media_dir)
    directory = ctx.settings.temp_dir/job_id/ctx.lease.token
    try:
        ctx.check_cancelled()
        with ctx.engine.connect() as conn:
            _fence(conn, ctx)
            data = _validate_recipe(conn, recipe, account)
            existing = artifact(conn, account, job_id)
        if existing is not None:
            file_verified(paths, account, existing)
            if (existing["producer"]["recipe_sha256"] != hash_payload(recipe)
                    or existing["rights_class"] != recipe["rights"] or existing["rights_version"] != 1):
                raise AvatarError("AVATAR_ARTIFACT_CHANGED")
            return {"sha256":existing["sha256"],"metrics":existing["producer"]["metrics"],"reused":True}
        path, media, metrics = _render(ctx, directory, data, recipe)
        digest, size = sha256_file(path), path.stat().st_size
        with write_transaction(ctx.engine) as conn:
            _fence(conn, ctx)
            _validate_recipe(conn, recipe, account)
            ctx.check_cancelled()
            now = utcnow()
            rel = paths.source_rel_path(job_id, ".mp4")
            paths.resolve_rel(account,"src").mkdir(parents=True,exist_ok=True)
            out = paths.resolve_rel(account,rel)
            # If a worker died after file promotion but before the row committed,
            # the same job must recover the exact bytes or stop.
            if out.exists():
                if out.stat().st_size != size or sha256_file(out)!=digest:
                    raise AvatarError("AVATAR_ARTIFACT_CHANGED")
            else:
                move_no_overwrite(path, out)
            conn.execute(_artifacts.insert().values(
                id=job_id, account_id=account, artifact_class="SOURCE_LOCAL", state="COMPLETE",
                producer_key=f"avatar:{job_id}", producer={"method":"AVATAR_MARK","recipe_sha256":hash_payload(recipe),
                                                          "metrics":metrics},
                rel_path=rel, sha256=digest, size_bytes=size, media_type="video/mp4", time_domain="SOURCE",
                original_name=recipe["rig"].split("/")[0] + "-avatar.mp4", media_info=media, retention_class="KEEP_WITH_RUN",
                rights_class=recipe["rights"], rights_version=1, rights_basis=recipe["rights_basis"],
                rights_evidence_note=f"Local speech {recipe['audio_sha256']}; character {recipe['character_sha256']}",
                rights_attested_by="ui", rights_attested_at=now))
            audit.record(conn, actor="ui", action="rights.attested", entity_type="artifact", entity_id=job_id,
                         detail={"class":recipe["rights"],"version":1,"recipe_sha256":hash_payload(recipe)})
        return {"sha256":digest,"metrics":metrics,"reused":False}
    except (AvatarError, ValueError) as exc:
        raise PermanentJobError(str(exc)) from exc
    finally:
        if directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)
