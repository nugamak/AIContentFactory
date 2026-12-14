"""A single, explicit observation of a Replicate job for a frozen Daily shot."""
import re

from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative import reference_cut, replicate_result, returned_take
from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily as daily
from factory.backend.workers.handlers import register

STAGE = "creative.daily.replicate"
jobs = Job.__table__


def _shot(conn, engine, slug, entry, packet_sha, scene):
    packet = daily.production_packet(engine, slug, entry, connection=conn)
    if packet["packet_sha256"] != packet_sha:
        daily.fail("CUT_PACKET_STALE")
    shot = next((s for s in reference_cut.selection_options(conn, slug, packet) if s["scene_id"] == scene), None)
    if not shot:
        daily.fail("CUT_PACKET_STALE")
    return shot, {"account_id": daily._account(conn, slug), "account_slug": slug, "entry_id": entry,
                  "packet_sha256": packet_sha, "scene_id": scene, "direction_sha256": shot["direction_sha256"],
                  "plan_id": packet["plan_id"], "plan_version": packet["plan_version"],
                  "prompt_sha256": sha256_hex(shot["prompt"].encode())}


def _latest(conn, ref):
    where = [jobs.c.payload[k].as_string() == ref[k] for k in ("entry_id", "packet_sha256", "scene_id")]
    return conn.execute(select(jobs).where(jobs.c.account_id == ref["account_id"], jobs.c.stage == STAGE,
                        *where).order_by(jobs.c.created_at.desc(), jobs.c.id.desc()).limit(1)).first()


def _view(row):
    if row is None:
        return None
    data = row.payload
    result = row.result or {}
    reason = re.fullmatch(r"(?:PermanentJobError: )?((?:PREDICTION_|RESULT_|CUT_|DELIVERY_|SINGLE_|DAILY_|REPLICATE_)[A-Z_]+)", row.last_error or "")
    return {"job_id": row.id, "state": row.state, "phase": result.get("phase"),
            "take_sha256": result.get("digest"), "reason": reason[1] if reason else None,
            **{k: data[k] for k in ("prediction", "model", "prompt_sha256", "plan_version", "scene_id")}}


def status(engine, slug, entry, packet, scene):
    with engine.connect() as conn:
        _, ref = _shot(conn, engine, slug, entry, packet, scene)
        return {"observation": _view(_latest(conn, ref))}


def enqueue(engine, slug, entry, body):
    if not body["confirmed"]:
        daily.fail("CUT_TAKE_PERMISSION_REQUIRED", 422)
    with write_transaction(engine) as conn:
        _, ref = _shot(conn, engine, slug, entry, body["packet_sha256"], body["scene_id"])
        if body["direction_sha256"] != ref["direction_sha256"]:
            daily.fail("CUT_PACKET_STALE")
        payload = {**ref, **{k: body[k] for k in ("model", "prediction", "rights", "evidence", "previous")}}
        previous = _latest(conn, ref)
        if previous and previous.payload == payload:
            return {"observation": _view(previous)}
        if (previous.id if previous else None) != body["previous"]:
            daily.fail("PREDICTION_RELOAD")
        if previous and previous.state not in ("COMPLETED", "FAILED", "CANCELLED", "DEAD_LETTER"):
            daily.fail("PREDICTION_IN_PROGRESS")
        from factory.backend.services.media_generation import check_prediction_owner
        check_prediction_owner(conn, body["prediction"], ref, body["model"])
        # A shared provider credential must never reassign another shot's prediction.
        owner = conn.scalar(select(jobs.c.payload).where(
            jobs.c.stage == STAGE, jobs.c.payload["prediction"].as_string() == body["prediction"]
        ).order_by(jobs.c.created_at, jobs.c.id).limit(1))
        if owner and any(owner[k] != payload[k] for k in (*ref, "model")):
            daily.fail("PREDICTION_BINDING_CONFLICT")
        if previous and previous.payload["prediction"] == body["prediction"] and (previous.result or {}).get("digest"):
            return {"observation": _view(previous)}
        enqueue_in(conn, JobSpec(STAGE, ResourceClass.NET, payload, account_id=ref["account_id"],
                                 idempotency_key=hash_payload([STAGE, payload]), max_attempts=1))
        return {"observation": _view(_latest(conn, ref))}


def _check(ctx, conn):
    daily._fenced(conn, ctx.lease)
    p = ctx.payload
    row = conn.execute(select(jobs).where(jobs.c.id == ctx.lease.job_id)).one()
    if row.account_id != p["account_id"] or row.payload != p or row.idempotency_key != hash_payload([STAGE, p]):
        daily.fail("PREDICTION_BINDING_CONFLICT")
    shot, ref = _shot(conn, ctx.engine, p["account_slug"], p["entry_id"], p["packet_sha256"], p["scene_id"])
    if any(p[k] != v for k, v in ref.items()):
        daily.fail("CUT_PACKET_STALE")
    return shot, row.result


@register(STAGE)
def observe(ctx):
    p = ctx.payload
    try:
        with ctx.engine.connect() as conn:
            _, saved = _check(ctx, conn)
        if saved:
            return saved
        ctx.check_cancelled()
        ctx.report_progress(deadline_in_s=100)
        tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
        if not tools or not tools.ffprobe:
            raise replicate_result.ResultError("PREDICTION_FFPROBE_REQUIRED")
        path = ctx.attempt_dir / "take.mp4"
        try:
            receipt = replicate_result.fetch(p["prediction"], p["model"], path, tools.ffprobe,
                                              expected_prompt_sha256=p["prompt_sha256"])
            data = path.read_bytes()
        finally:
            path.unlink(missing_ok=True)
        if not 0 < len(data) <= replicate_result.MAX_TAKE or sha256_hex(data) != receipt["sha256"]:
            raise replicate_result.ResultError("RESULT_CHANGED")
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            shot, saved = _check(ctx, conn)
            if saved:
                return saved
            result = attach_result(conn, p, shot, receipt, data)
            conn.execute(jobs.update().where(jobs.c.id == ctx.lease.job_id).values(result=result))
        return result
    except replicate_result.ResultError as exc:
        # A check may finish successfully while the external prediction is still pending.
        if str(exc) == "PREDICTION_PENDING":
            return {"phase": "PENDING"}
        raise PermanentJobError(str(exc)) from None
    except ReviewError as exc:
        raise PermanentJobError(exc.code) from None
    except OSError:
        raise PermanentJobError("PREDICTION_LOCAL_IO") from None


def attach_result(conn, p, shot, receipt, data):
    blob = CreativeReference.__table__
    digest = receipt["sha256"]
    current = conn.scalar(select(blob.c.data).where(blob.c.account_id == p["account_id"], blob.c.digest == digest))
    if current is None:
        conn.execute(blob.insert().values(account_id=p["account_id"], digest=digest,
                                          data=data, media_type="video/mp4"))
    elif current != data:
        daily.fail("CUT_TAKE_CHANGED")
    grant = {k: p[k] for k in ("packet_sha256", "scene_id", "direction_sha256", "rights", "evidence",
                                "prompt_sha256", "model", "plan_version")}
    grant.update(digest=digest, provider=receipt["provider"], provider_job_id=p["prediction"],
                 input_sha256=receipt["input_sha256"], fictional_visual_only=True)
    result = returned_take.attach(conn, p["account_id"], p["packet_sha256"], shot, grant)
    result.update(phase="ATTACHED", size_bytes=len(data), input_sha256=receipt["input_sha256"])
    return result
