"""Explicitly prepare a local text proposal. Only the current account and entry may read a completed result."""
import re

from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.creative import local_script
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.services import social_daily as daily
from factory.backend.workers.handlers import register

STAGE = "creative.daily.script"
UNSUCCESSFUL = {JobState.FAILED, JobState.CANCELLED, JobState.DEAD_LETTER}


def _code(message, default):
    error = re.fullmatch(r"(?:\w+: )?((?:SCRIPT|DAILY|SOCIAL|LOCAL_CONSENT)_[A-Z0-9_]+)", str(message))
    return error[1] if error else default


def _jobs(account, entry_id):
    return select(Job.id, Job.state, Job.payload, Job.result, Job.last_error, Job.idempotency_key).where(
        Job.account_id == account, Job.stage == STAGE, Job.payload["entry_id"].as_string() == entry_id)


def _profile(engine, slug, packet, gpu_enabled):
    runtime = local_script.runtime_status()
    try:
        local_script.validate_packet(engine, slug, packet)
    except ValueError as exc:
        return runtime, _code(exc, "SCRIPT_PACKET_UNSUPPORTED"), False
    if not gpu_enabled:
        return runtime, "SCRIPT_GPU_DISABLED", True
    if not runtime["available"]:
        return runtime, _code(runtime["reason"], "SCRIPT_RUNTIME_UNAVAILABLE"), True
    return runtime, None, True


def _verify_result(result, packet, payload):
    expected = {k: packet[k] for k in ("account_slug", "entry_id", "packet_sha256", "plan_id", "plan_version", "plan_sha256", "language")}
    if payload.get("topic"):
        expected.update(continuity=local_script.LINKED, topic=payload["topic"])
    actor, = packet["cast"]
    expected.update(character_id=actor["id"], character_version=actor["version"])
    if (not isinstance(result, dict) or result.get("schema") != "factory.local-script.v1"
            or any(result.get(k) != v for k, v in expected.items())
            or not isinstance(result.get("provenance"), dict)
            or result["provenance"].get("model_sha256") != payload["model_sha256"]
            or result["provenance"].get("seed") != payload["seed"]
            or result.get("proposal_sha256") != hash_payload({k:v for k,v in result.items() if k != "proposal_sha256"})):
        daily.fail("SCRIPT_RESULT_CHANGED")


def validate_import(engine, slug, entry_id, candidate):
    """Check a supplied proposal without running a model or writing a plan or job."""
    packet = daily.production_packet(engine, slug, entry_id)
    provenance = candidate.get("provenance")
    if not isinstance(provenance, dict):
        daily.fail("SCRIPT_RESULT_CHANGED", 422)
    pinned = {"model": local_script.MODEL, "model_sha256": local_script.MODEL_SHA,
              "model_revision": local_script.REVISION, "runner_sha256": local_script.RUNNER_SHA,
              "runner_build": local_script.BUILD}
    seed = provenance.get("seed")
    if (type(seed) is not int or not 0 <= seed < 2**32 or
            any(provenance.get(key) != value for key, value in pinned.items())):
        daily.fail("SCRIPT_MODEL_CHANGED", 422)
    try:
        local_script.validate_packet(engine, slug, packet)
        shots = local_script.validate_shots({"shots": candidate.get("shots")})
        local_script.validate_variation(packet, shots)
    except ValueError as exc:
        daily.fail(_code(exc, "SCRIPT_RESPONSE_FORMAT"), 422)
    _verify_result(candidate, packet, {"model_sha256": local_script.MODEL_SHA, "seed": seed})
    return {"proposal_sha256": candidate["proposal_sha256"], "packet_sha256": packet["packet_sha256"]}


def _dto(row, packet, runtime, reason, eligible):
    result, error = None, None
    if row:
        if row.payload["packet_sha256"] != packet["packet_sha256"]:
            error = "SCRIPT_PACKET_STALE"
        elif not eligible:
            error = reason
        elif row.state == JobState.COMPLETED:
            _verify_result(row.result, packet, row.payload)
            result = row.result
        elif row.state in {JobState.FAILED, JobState.DEAD_LETTER}:
            error = _code(row.last_error, "SCRIPT_JOB_FAILED")
    return {"job_id": row.id if row else None, "state": row.state if row else "NOT_STARTED",
            "packet_sha256": packet["packet_sha256"], "model_available": not reason,
            "model": runtime["model"], "unavailable_reason": reason, "error_code": error, "proposal": result}


def status(engine, slug, entry_id, job_id=None, *, gpu_enabled):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        query = _jobs(account, entry_id)
        if job_id:
            query = query.where(Job.id == job_id)
        row = conn.execute(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(1)).one_or_none()
        if job_id and not row:
            daily.fail("SCRIPT_JOB_NOT_FOUND", 404)
        return _dto(row, packet, *_profile(engine, slug, packet, gpu_enabled))


def enqueue(engine, slug, entry_id, body, *, gpu_enabled, fence=None, linked=False, writer_seed=None):
    with write_transaction(engine) as conn:
        if fence is not None:
            fence(conn)
        account = daily._account(conn, slug)
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        if body.packet_sha256 != packet["packet_sha256"]:
            daily.fail("SCRIPT_PACKET_STALE")
        runtime, reason, eligible = _profile(engine, slug, packet, gpu_enabled)
        payload = {"account_id": account, "account_slug": slug, "entry_id": entry_id,
                   "packet_sha256": body.packet_sha256, "seed": int(body.packet_sha256[:8], 16) & 0x7fffffff,
                   "model_sha256": runtime["model_sha256"]}
        if writer_seed is not None:
            if not linked or not fence or type(writer_seed) is not int or not 0 <= writer_seed < 2**31:
                daily.fail("SCRIPT_PACKET_STALE")
            payload["seed"] = writer_seed
        if linked:
            if fence is None:
                daily.fail("SCRIPT_PACKET_STALE")
            payload.update(topic=daily._entry(conn, account, entry_id)["brief"]["topic"], continuity=local_script.LINKED)
        if body.previous_job_id:
            payload["previous_job_id"] = body.previous_job_id
        spec = JobSpec(STAGE, ResourceClass.GPU, payload, account_id=account, max_attempts=1)
        query = _jobs(account, entry_id)
        existing = conn.execute(query.where(Job.idempotency_key == spec.key())).one_or_none()
        if existing:
            return _dto(existing, packet, runtime, reason, eligible)
        if reason:
            daily.fail(reason)
        if kill_switch_engaged(conn):
            daily.fail("SOCIAL_FACTORY_STOPPED")
        latest = conn.execute(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(1)).one_or_none()
        if latest and latest.state not in UNSUCCESSFUL | {JobState.COMPLETED}:
            daily.fail("SCRIPT_JOB_IN_PROGRESS")
        if body.previous_job_id and (not latest or latest.id != body.previous_job_id or latest.state not in UNSUCCESSFUL):
            daily.fail("SCRIPT_JOB_CHANGED")
        job = enqueue_in(conn, spec)
        return _dto(conn.execute(query.where(Job.id == job.job_id)).one(), packet, runtime, reason, eligible)


@register(STAGE)
def generate(ctx):
    p = ctx.lease.payload

    def current():
        with ctx.engine.connect() as conn:
            daily._fenced(conn, ctx.lease)
            if daily._account(conn, p["account_slug"]) != p["account_id"]:
                daily.fail("SCRIPT_ACCOUNT_CHANGED")
            packet = daily.production_packet(ctx.engine, p["account_slug"], p["entry_id"], connection=conn)
            if packet["packet_sha256"] != p["packet_sha256"]:
                daily.fail("SCRIPT_PACKET_STALE")
            return packet

    ctx.check_cancelled()
    packet = current()
    runtime, reason, _ = _profile(ctx.engine, p["account_slug"], packet, ctx.settings.gpu_enabled)
    if reason or runtime["model_sha256"] != p["model_sha256"]:
        daily.fail(reason or "SCRIPT_MODEL_CHANGED")
    with ctx.gpu():
        ctx.check_cancelled()
        result = local_script.generate_draft(ctx.engine, p["account_slug"], packet, seed=p["seed"], cancel=ctx.cancel,
                                           **({"topic": p["topic"]} if p.get("continuity") else {}))
    ctx.check_cancelled()
    packet = current()
    local_script.validate_packet(ctx.engine, p["account_slug"], packet)
    _verify_result(result, packet, p)
    return result
