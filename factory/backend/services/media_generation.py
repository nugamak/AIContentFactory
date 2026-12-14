"""Opt-in Daily text-to-video. A durable AI call is the single dispatch barrier."""
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select

from factory.backend.ai import budget
from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload, new_ulid, sha256_hex, utcnow
from factory.backend.creative import replicate_result
from factory.backend.creative.media_provider import MediaGenerationProvider, ReplicateWan
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import daily_prediction as takes, social_daily as daily
from factory.backend.services.integrations_service import BUDGET_TIME_ZONE
from factory.backend.workers.handlers import register

STAGE = "creative.daily.generate"
PROVIDER: MediaGenerationProvider = ReplicateWan()
PERMIT = "daily-video-permit.json"
calls = AICall.__table__


class Permit(BaseModel):
    """Provisioned outside the web app. Never shipped in a kit or derived from AI caps."""
    model_config = ConfigDict(extra="forbid")
    account_id: str
    packet_sha256: str
    model: str
    currency: Literal["USD"]
    max_micros: int = Field(strict=True, gt=0, le=150_000)
    requests: list[str] = Field(min_length=1, max_length=3)
    expires_at: AwareDatetime


def _request(conn, engine, slug, entry, packet, scene):
    shot, ref = takes._shot(conn, engine, slug, entry, packet, scene)
    doc = daily.production_packet(engine, slug, entry, connection=conn)
    section = doc["shots"][shot["number"] - 1]
    if section["end_s"] - section["start_s"] != 5:
        daily.fail("PREDICTION_UNSUPPORTED_SHOT")
    try:
        inputs = PROVIDER.inputs(shot["prompt"], doc["ratio"])
    except replicate_result.ResultError as exc:
        daily.fail(str(exc))
    request = {**ref, "model": PROVIDER.model, "provider": PROVIDER.provider,
               "input_sha256": hash_payload(inputs), "estimate": PROVIDER.estimate.public()}
    return shot, inputs, {**request, "request_sha256": hash_payload(request)}


def _gate(conn, settings, ref, now):
    if not settings.media_generation_enabled or settings.desktop_discovery_only or kill_switch_engaged(conn):
        return "SESSION_DISABLED"
    try:
        path = settings.data_dir / PERMIT
        if path.is_symlink() or path.stat().st_size > 8192:
            return "OWNER_PERMIT_REQUIRED"
        permit = Permit.model_validate_json(path.read_bytes())
        if (permit.account_id != ref["account_id"] or permit.packet_sha256 != ref["packet_sha256"]
                or permit.model != ref["model"] or permit.expires_at <= now
                or ref["request_sha256"] not in permit.requests
                or len(permit.requests) * PROVIDER.estimate.amount_micros > permit.max_micros):
            return "OWNER_PERMIT_REQUIRED"
        budget.check_reservation(conn, budget.get_policy(conn, BUDGET_TIME_ZONE), PROVIDER.estimate, now)
    except (OSError, ValueError, OverflowError):
        return "OWNER_PERMIT_REQUIRED"
    except budget.BudgetError as exc:
        return exc.code
    return None


def _key(ref):
    # Do not let a second consent, price change or model update buy the same shot twice.
    return hash_payload([STAGE, ref["account_id"], ref["entry_id"], ref["packet_sha256"], ref["scene_id"]])


def _view(conn, settings, ref):
    row = conn.execute(select(Job.__table__).where(Job.idempotency_key == _key(ref))).one_or_none()
    call = conn.execute(select(calls).where(calls.c.subject_key == _key(ref), calls.c.role == "DAILY_VIDEO")).one_or_none()
    phase = (row.result or {}).get("phase") if row else None
    prediction = (call.provider_meta or {}).get("prediction") if call else None
    if call and not phase:
        phase = "POLLING" if prediction else "OUTCOME_UNKNOWN"
        if row and row.state == "RUNNING" and not prediction and call.state == "SUBMITTING":
            phase = "DISPATCHING"
        if row and prediction and row.state in ("FAILED", "CANCELLED", "DEAD_LETTER"):
            phase = "CHECK_REQUIRED"
    return {**ref, "blocked": _gate(conn, settings, ref, utcnow()) if not row else None,
            "state": row.state if row else None, "job_id": row.id if row else None,
            "prediction": prediction, "phase": phase, "digest": (row.result or {}).get("digest") if row else None,
            "reserved_micros": call.estimated_cost_micros if call else None}


def quote(engine, settings, slug, entry, packet, scene):
    with engine.connect() as conn:
        _, _, ref = _request(conn, engine, slug, entry, packet, scene)
        return _view(conn, settings, ref)


def enqueue(engine, settings, slug, entry, body):
    if not body["confirmed"]:
        daily.fail("PREDICTION_CONFIRMATION_REQUIRED", 422)
    with write_transaction(engine) as conn:
        _, _, ref = _request(conn, engine, slug, entry, body["packet_sha256"], body["scene_id"])
        if ref["request_sha256"] != body["request_sha256"] or ref["direction_sha256"] != body["direction_sha256"]:
            daily.fail("CUT_PACKET_STALE")
        current = _view(conn, settings, ref)
        if current["job_id"]:
            return current
        if current["blocked"]:
            daily.fail(current["blocked"], 403)
        payload = {**ref, "evidence": body["evidence"], "rights": body["rights"]}
        enqueue_in(conn, JobSpec(STAGE, ResourceClass.NET, payload, account_id=ref["account_id"],
                                 idempotency_key=_key(ref), max_attempts=9))
        return _view(conn, settings, ref)


def check_prediction_owner(conn, prediction, ref, model):
    # Never allow an imported prediction to cross account or scene boundaries.
    owner = conn.execute(select(calls).where(calls.c.role == "DAILY_VIDEO",
        calls.c.provider_meta["prediction"].as_string() == prediction)).first()
    if owner and (owner.subject_key != _key(ref) or owner.model != model):
        daily.fail("PREDICTION_BINDING_CONFLICT")


def _bound(ctx, conn):
    daily._fenced(conn, ctx.lease)
    p = ctx.payload
    row = conn.execute(select(Job.__table__).where(Job.id == ctx.lease.job_id)).one()
    shot, inputs, ref = _request(conn, ctx.engine, p["account_slug"], p["entry_id"], p["packet_sha256"], p["scene_id"])
    if (row.idempotency_key != _key(ref) or row.account_id != ref["account_id"] or row.payload != p
            or row.stage != STAGE or any(p.get(k) != v for k, v in ref.items())):
        daily.fail("PREDICTION_BINDING_CONFLICT")
    return shot, inputs, row.result


def _dispatch(ctx):
    """Commit a hold BEFORE network I/O. Any existing hold prohibits a second POST."""
    p = ctx.payload
    token = replicate_result.read_credential("replicate", "REPLICATE_API_TOKEN")
    if not token:
        daily.fail("REPLICATE_CREDENTIAL_REQUIRED")
    with write_transaction(ctx.engine) as conn:
        _, inputs, _ = _bound(ctx, conn)
        call = conn.execute(select(calls).where(calls.c.role == "DAILY_VIDEO",
                            calls.c.subject_key == _key(p))).one_or_none()
        if call:
            prediction = (call.provider_meta or {}).get("prediction")
            if not prediction or call.job_id != ctx.lease.job_id or call.request_sha256 != p["request_sha256"]:
                daily.fail("PREDICTION_DISPATCH_UNKNOWN")
            return call.id, prediction
        now = utcnow()
        reason = _gate(conn, ctx.settings, p, now)
        if reason:
            daily.fail(reason)
        call_id = new_ulid()
        conn.execute(calls.insert().values(id=call_id, provider=p["provider"], model=p["model"], role="DAILY_VIDEO",
            owner_scope="GLOBAL", global_reason="Daily shot " + p["entry_id"], account_id=p["account_id"],
            subject_key=_key(p), job_id=ctx.lease.job_id, request_id=call_id, request_sha256=p["request_sha256"],
            prompt_sha256=p["prompt_sha256"], prompt_id="daily.video", prompt_version=1, schema_id="daily.video.v1",
            state="RESERVED", success=False, created_at=now, estimated_cost_currency=PROVIDER.estimate.currency,
            estimated_cost_micros=PROVIDER.estimate.amount_micros))
        conn.execute(calls.update().where(calls.c.id == call_id).values(state="SUBMITTING", submitted_at=now))
    try:
        prediction = PROVIDER.create(inputs, token)
    except replicate_result.ResultError:
        with write_transaction(ctx.engine) as conn:
            conn.execute(calls.update().where(calls.c.id == call_id).values(state="OUTCOME_UNKNOWN",
                        finished_at=utcnow(), error_class="TRANSPORT"))
        raise
    # Keep even a late acknowledgement on its own immutable call. No stale worker can attach media.
    with write_transaction(ctx.engine) as conn:
        check_prediction_owner(conn, prediction, p, p["model"])
        owner = conn.scalar(select(Job.payload).where(Job.stage == takes.STAGE,
                            Job.payload["prediction"].as_string() == prediction))
        if owner and _key(owner) != _key(p):
            daily.fail("PREDICTION_BINDING_CONFLICT")
        conn.execute(calls.update().where(calls.c.id == call_id).values(provider_meta={"prediction": prediction}))
    return call_id, prediction


@register(STAGE)
def generate(ctx):
    try:
        if not ctx.settings.media_generation_enabled or ctx.settings.desktop_discovery_only:
            daily.fail("PREDICTION_SESSION_DISABLED")
        with ctx.engine.connect() as conn:
            _, inputs, saved = _bound(ctx, conn)
        if saved:
            return saved
        ctx.check_cancelled()
        ctx.report_progress(deadline_in_s=145)
        tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
        if not tools or not tools.ffprobe:
            daily.fail("PREDICTION_FFPROBE_REQUIRED")
        path = replicate_result.check_destination(ctx.attempt_dir / "take.mp4")
        call_id, prediction = _dispatch(ctx)
        ctx.check_cancelled()
        p = {**ctx.payload, "prediction": prediction}
        try:
            receipt = PROVIDER.receive(prediction, inputs, p["prompt_sha256"], path, tools.ffprobe)
            data = path.read_bytes()
        finally:
            path.unlink(missing_ok=True)
        if not 0 < len(data) <= replicate_result.MAX_TAKE or sha256_hex(data) != receipt["sha256"]:
            daily.fail("RESULT_CHANGED")
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            shot, _, saved = _bound(ctx, conn)
            if saved:
                return saved
            result = takes.attach_result(conn, p, shot, receipt, data)
            conn.execute(calls.update().where(calls.c.id == call_id).values(state="SUCCESS", success=True,
                        output_sha256=receipt["sha256"], finished_at=utcnow()))
            conn.execute(Job.__table__.update().where(Job.id == ctx.lease.job_id).values(result=result))
        return result
    except replicate_result.ResultError as exc:
        if str(exc) in ("PREDICTION_PENDING", "PREDICTION_READ_FAILED", "RESULT_TIMEOUT", "RESULT_READ_FAILED",
                        "DELIVERY_READ_FAILED"):
            raise TransientJobError(str(exc)) from None
        raise PermanentJobError(str(exc)) from None
    except ReviewError as exc:
        raise PermanentJobError(exc.code) from None
    except OSError:
        raise PermanentJobError("PREDICTION_LOCAL_IO") from None
