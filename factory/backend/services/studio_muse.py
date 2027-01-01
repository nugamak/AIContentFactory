"""Account-pinned Studio recipes with a separate opt-in NET lease for Meta."""
import errno
import re
from collections import Counter
from datetime import UTC, datetime
from math import isfinite

import psutil
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.ai.contract import FailureKind
from factory.backend.api.routes import creative
from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload, new_ulid, sha256_hex, utcnow
from factory.backend.creative import muse, server_video
from factory.backend.creative.media_provider import MediaGenerationProvider
from factory.backend.creative.models import CreativeVersion
from factory.backend.creative.replicate_result import ResultError
from factory.backend.database.base import write_transaction
from factory.backend.database.models import (
    AICall, Artifact, AuditLog, ContentItem, EditDocumentVersion, Job, PipelineRun,
)
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in, resume_muse_read_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError, classify
from factory.backend.jobs.states import ErrorClass, JobState, ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc, master, service as review
from factory.backend.services import audit, social_daily as daily, studio_meta as meta_video, whole_review
from factory.backend.workers import progress
from factory.backend.workers.context import ResourceUnavailable
from factory.backend.workers.handlers import register

STAGE = "creative.studio.muse_mock"
KIND = "muse_workflow"
ROLE = "STUDIO_MUSE_MOCK"
POLL_WINDOW_S = 10 * 60
POLL_REASONS = {"MUSE_PENDING": "PENDING", "MUSE_GET_429": "HTTP_429", "MUSE_GET_503": "HTTP_503",
                "MUSE_READ_FAILED": "READ_FAILED"}
calls = AICall.__table__
jobs = Job.__table__
versions = CreativeVersion.__table__


def _tools(settings):
    tools = ffmpeg.locate(settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        daily.fail("MUSE_FFMPEG_REQUIRED", 503)
    return tools


def _connected(conn, account):
    return conn.scalar(select(AuditLog.id).where(AuditLog.entity_type == "account", AuditLog.entity_id == account,
                       AuditLog.action == "muse.mock.connected").limit(1)) is not None


def connect(engine, settings, slug):
    _tools(settings)
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        if not _connected(conn, account):
            audit.record(conn, actor="ui", action="muse.mock.connected", entity_type="account", entity_id=account,
                         detail={"model": muse.MODEL, "network": False})
        return {"account_id": account, "connected": True, "mode": "MOCK"}


def _server_view(row):
    return {"id": row.document_id, "origin": row.payload["origin"], "model": row.payload["model"], "mode": "MOCK"}


def _servers(account):
    return select(versions).where(versions.c.kind == server_video.KIND,
                                  versions.c.account_id == account, versions.c.version == 1)


def _server(conn, account, key):
    row = conn.execute(_servers(account).where(versions.c.document_id == key)).one_or_none()
    if not row:
        daily.fail("SERVER_PROFILE_MISSING", 404)
    return _verified_server(row, account)


def _verified_server(row, account):
    try:
        canonical = server_video.profile(row.payload["origin"], row.payload["model"])
    except (ValueError, KeyError, TypeError):
        daily.fail("SERVER_PROFILE_CHANGED")
    if (row.payload != dict(canonical, account_id=account) or hash_payload(row.payload) != row.digest
            or row.digest[:36] != row.document_id):
        daily.fail("SERVER_PROFILE_CHANGED")
    return row


def connect_server(engine, settings, slug, origin, model):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
    try:
        profile = server_video.profile(origin, model)
    except ValueError:
        daily.fail("SERVER_PROFILE_INVALID", 422)
    _tools(settings)
    try:
        server_video.probe(profile)
    except ResultError:
        daily.fail("SERVER_PROBE_FAILED")
    payload = dict(profile, account_id=account)
    key = hash_payload(payload)[:36]
    with write_transaction(engine) as conn:
        if daily._account(conn, slug) != account:
            daily.fail("SERVER_PROFILE_CHANGED")
        with Session(conn) as session:
            creative.append(session, account, server_video.KIND, key, 0, payload)
        return {"account_id": account, "server": _server_view(_server(conn, account, key))}


def _stage(spec):
    return meta_video.STAGE if spec.get("provider") == muse.META_PROVIDER else STAGE


def _key(account, spec):
    if _stage(spec) == meta_video.STAGE:
        return spec["request_sha256"]
    # A transport fault selector, a new tab or a second save cannot buy another operation.
    if "server_id" in spec:
        return hash_payload([STAGE, account, server_video.PROVIDER, spec["server_sha256"], spec["input"]])
    return hash_payload([STAGE, account, spec["input"]])


def _prior_mock(spec):
    return (spec.get("provider") == muse.PROVIDER and "server_id" not in spec
            and muse.MODEL != muse.MOCK_MODEL_V1 and spec["input"]["model"] == muse.MOCK_MODEL_V1)


def _spec(conn, account, prompt, scenario, server_id, *, prior_mock=False):
    prompt = " ".join(prompt.split())
    if server_id is not None:
        row = _server(conn, account, server_id)
        return {"schema": "studio.server-video/1", "account_id": account, "provider": server_video.PROVIDER,
                "server_id": server_id, "server_sha256": row.digest, "scenario": scenario,
                "input": server_video.inputs(row.payload, prompt, "9:16")}
    if not _connected(conn, account):
        daily.fail("MUSE_CONNECT_FIRST")
    inputs = muse.inputs(prompt, "9:16")
    if prior_mock:
        inputs = dict(inputs, model=muse.MOCK_MODEL_V1)
    return {"schema": "studio.muse/1", "account_id": account, "provider": muse.PROVIDER,
            "input": inputs, "scenario": scenario}


def save(engine, slug, prompt, scenario, server_id=None):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        spec = _spec(conn, account, prompt, scenario, server_id)
        key = _key(account, spec)
        with Session(conn) as session:
            # One immutable lane per input. The unique account/document PK serializes concurrent saves.
            return creative.append(session, account, KIND, key[:36], 0, spec)


def _plan(conn, account, doc, *, history=False):
    """Only GET may validate an old simulator recipe. All commands require the current model."""
    row = conn.execute(select(versions).where(versions.c.kind == KIND, versions.c.account_id == account,
                       versions.c.document_id == doc, versions.c.version == 1)).one_or_none()
    if not row:
        daily.fail("MUSE_WORKFLOW_MISSING", 404)
    spec = row.payload
    try:
        if (hash_payload(spec) != row.digest or spec["scenario"] not in ("normal", "restart", "lost")
                or spec != (meta_video.validate(conn, account, spec) if _stage(spec) == meta_video.STAGE else
                            _spec(conn, account, spec["input"]["prompt"], spec["scenario"], spec.get("server_id"),
                                  prior_mock=history and _prior_mock(spec)))
                or doc != _key(account, spec)[:36]):
            daily.fail("MUSE_WORKFLOW_CHANGED")
    except (KeyError, AttributeError, TypeError, ResultError):
        daily.fail("MUSE_WORKFLOW_CHANGED")
    return row


def _payload(account, slug, plan, *, conn=None):
    data = dict(account=account, slug=slug, doc=plan.document_id, digest=plan.digest, scenario=plan.payload["scenario"])
    if _stage(plan.payload) == meta_video.STAGE:
        data.update({k: plan.payload[k] for k in ("project_run", "request_sha256", "grant_sha256")})
    if "server_id" in plan.payload:
        data["server_id"] = plan.payload["server_id"]
    if conn is not None and _stage(plan.payload) == STAGE:
        from factory.backend.services import video_workflow
        launch = video_workflow.launch_digest(conn, account, plan.document_id)
        if launch:
            data["video_launch_sha256"] = launch
    return data


def _provider_id(job):
    if job.stage == meta_video.STAGE:
        return muse.META_PROVIDER
    return server_video.PROVIDER if "server_id" in job.payload else muse.PROVIDER


def _method(job):
    if job.stage == meta_video.STAGE:
        return "META_VIDEO"
    return "SERVER_VIDEO_MOCK" if "server_id" in job.payload else "MUSE_MOCK"


def start(engine, slug, doc, sha):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        plan = _plan(conn, account, doc)
        if _stage(plan.payload) != STAGE or sha != plan.digest or kill_switch_engaged(conn):
            daily.fail("MUSE_START_BLOCKED")
        job = enqueue_mock(conn, account, slug, plan)
        return {"job_id": job.job_id, "account_id": account}


def enqueue_mock(conn, account, slug, plan, *, due=None):
    """One operation per canonical input across Studio, graph versions and schedules."""
    if _stage(plan.payload) != STAGE or kill_switch_engaged(conn):
        daily.fail("MUSE_START_BLOCKED")
    return enqueue_in(conn, JobSpec(STAGE, ResourceClass.CPU, _payload(account, slug, plan, conn=conn),
                      account_id=account, idempotency_key=_key(account, plan.payload), not_before=due))


def _call(conn, account, job_id):
    return conn.execute(select(calls).where(calls.c.account_id == account, calls.c.role.in_((ROLE, meta_video.ROLE)),
                        calls.c.job_id == job_id)).one_or_none()


def _matches(call, job, inputs):
    return ((meta_video.billing_matches(call, job) if job.stage == meta_video.STAGE else call.role == ROLE)
            and call.provider == _provider_id(job) and call.model == inputs["model"]
            and call.subject_key == job.idempotency_key and call.request_sha256 == hash_payload(inputs))


def _recheck_window(job, call, inputs):
    """Only a timed-out acknowledged read. Never infer an old clipped Retry-After."""
    data = job.result or {}
    if (not call or call.state != "OUTCOME_UNKNOWN" or call.error_class != "TIMEOUT"
            or call.success or not _matches(call, job, inputs) or data.get("review")
            or data.get("phase") not in ("POLLING", "RECHECK_QUEUED")):
        return None
    deadline, after = data["poll_deadline"], data["poll_after"]
    floor = data.get("recheck_after", after if after < deadline else None)
    if floor is None:
        return {"eligible": False, "available_at": None}
    due = datetime.fromtimestamp(max(deadline, after, floor), UTC)
    return {"eligible": utcnow() >= due, "available_at": due.isoformat()}


def recheck(engine, slug, doc, sha, job_id, operation):
    # Serialize stale tabs and double clicks. The ordinary Queue retry stays forbidden.
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        plan = _plan(conn, account, doc)
        job = conn.execute(select(jobs).where(jobs.c.id == job_id, jobs.c.account_id == account,
                           jobs.c.stage == STAGE, jobs.c.idempotency_key == _key(account, plan.payload))).one_or_none()
        call = _call(conn, account, job_id)
        if (not job or job.state != JobState.FAILED or job.last_error != "PermanentJobError: MUSE_POLL_TIMEOUT"
                or plan.digest != sha or job.payload != _payload(account, slug, plan, conn=conn)
                or (job.result or {}).get("phase") != "POLLING" or not call
                or (call.provider_meta or {}).get("id") != operation or not _accepted(conn, job, operation)
                or not (_recheck_window(job, call, plan.payload["input"]) or {}).get("eligible")
                or kill_switch_engaged(conn)):
            daily.fail("MUSE_RECHECK_BLOCKED")
        resume_muse_read_in(conn, job_id, operation)
        audit.record(conn, actor="ui", action="muse.recheck", entity_type="job", entity_id=job.id,
                     detail={"operation_id": operation, "recipe_sha256": sha})
        return {"job_id": job.id, "account_id": account}


def _poll_wait(job):
    """Project only a safe reason and the queue's earliest possible provider read."""
    data = job.result or {}
    interrupted = job.state == "RETRY_SCHEDULED" and job.last_error == "TransientJobError: MUSE_READ_FAILED"
    if interrupted and data.get("phase") in (None, "WAIT_RESTART"):
        # A first broken read uses normal Queue backoff. No polling window has
        # started yet. Never manufacture a deadline or manual recheck right.
        due = job.next_attempt_at
        return {"reason": "READ_FAILED", "content": False,
                "timing": "DUE" if due <= utcnow() else "SCHEDULED",
                "next_poll_at": due.isoformat(), "deadline_at": None}
    if job.state not in ("WAITING_RESOURCE", "RETRY_SCHEDULED") or data.get("phase") != "POLLING":
        return None
    # Older saved waits only have the queue reason. Reclaim can replace that field.
    reason = POLL_REASONS.get(data.get("poll_reason") or job.last_error, "RESUMING")
    if interrupted:
        reason = "READ_FAILED"
    due = max(job.next_attempt_at, datetime.fromtimestamp(data["poll_after"], UTC))
    deadline = datetime.fromtimestamp(data["poll_deadline"], UTC)
    now = utcnow()
    if now >= deadline:
        timing = "EXPIRED"
    elif due >= deadline:
        timing = "NO_POLL"
    else:
        timing = "DUE" if due <= now else "SCHEDULED"
    return {"reason": reason, "content": data.get("poll_content") is True and not interrupted
            and reason in ("HTTP_429", "HTTP_503", "READ_FAILED"),
            "timing": timing, "next_poll_at": due.isoformat() if timing in ("DUE", "SCHEDULED") else None,
            "deadline_at": deadline.isoformat()}


def _conflict_result(call_id):
    # Private to this job. Never persist the colliding operation or the other job here.
    return {"phase": "OUTCOME_UNKNOWN", "conflict_call_id": call_id}


def _conflict_call(call):
    return (call.state == "OUTCOME_UNKNOWN" and call.error_class == "BAD_RESPONSE"
            and call.provider_meta is None and not call.success and call.finished_at is not None
            and call.output_sha256 is None)


def _media_result(call_id):
    return {"phase": "CHECK_REQUIRED", "invalid_media_call_id": call_id}


def _invalid_media(job, call, inputs):
    return (job.result == _media_result(call.id) and call.state == "OUTCOME_UNKNOWN"
            and call.error_class == FailureKind.INVALID_OUTPUT.value and call.finished_at is not None
            and call.request_id == call.id and call.prompt_sha256 == sha256_hex(inputs["prompt"].encode())
            and not call.success and call.output_sha256 is None
            and (call.actual_cost_micros, call.actual_cost_currency) == (0, "USD"))


def _blocking_reason(job, call, operation, phase, inputs):
    """Project only a corroborated cause after the job, call and any operation were verified."""
    data = job.result or {}
    if data.get("phase") == "SOURCE_CONFLICT":
        return "SOURCE_CONFLICT"
    if (job.state != "FAILED" or not call or call.success or not call.finished_at
            or call.output_sha256 is not None or data.get("source_sha256") or data.get("review")):
        return None
    if (phase == "OUTCOME_UNKNOWN" and job.last_error == "PermanentJobError: MUSE_OPERATION_CONFLICT"
            and _conflict_call(call)
            # Fully failed jobs from #381 only have last_error and the bound terminal call.
            and (job.result is None or data == _conflict_result(call.id))):
        return "OPERATION_CONFLICT"
    if (phase == "CHECK_REQUIRED" and job.last_error == "PermanentJobError: MUSE_PROVIDER_FAILED"
            and operation and call.provider == server_video.PROVIDER
            and call.state == "DEFINITE_FAILURE" and call.error_class == "REJECTED"):
        return "PROVIDER_REJECTED"
    if (phase == "CHECK_REQUIRED" and job.last_error == "PermanentJobError: MUSE_MEDIA_MISMATCH"
            and operation and _invalid_media(job, call, inputs)):
        return "MEDIA_INVALID"
    return None


def read(engine, slug, doc=None, settings=None):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        result = dict(account_id=account, connected=_connected(conn, account), mode="MOCK")
        if not doc:
            rows = conn.execute(select(versions).where(versions.c.account_id == account, versions.c.kind == KIND)
                                .order_by(versions.c.document_id))
            plans = [{"id": r.document_id, "prompt": r.payload["input"]["prompt"],
                      **({"external": True} if _stage(r.payload) == meta_video.STAGE else {}),
                      **({"server_id": r.payload["server_id"]} if "server_id" in r.payload else {})} for r in rows]
            profiles = conn.execute(_servers(account).order_by(versions.c.document_id))
            # A damaged profile must not prevent reopening unrelated server or Muse history.
            available = []
            for profile in profiles:
                try:
                    available.append(_server_view(_verified_server(profile, account)))
                except review.ReviewError as exc:
                    if exc.code != "SERVER_PROFILE_CHANGED":
                        raise
            return {**result, "plans": plans, "servers": available}
        plan = _plan(conn, account, doc, history=True)
        archived = _prior_mock(plan.payload)
        if "server_id" in plan.payload:
            result["server"] = _server_view(_server(conn, account, plan.payload["server_id"]))
        job = conn.execute(select(jobs).where(jobs.c.account_id == account, jobs.c.stage == _stage(plan.payload),
                           jobs.c.idempotency_key == _key(account, plan.payload))).one_or_none()
        result.update(id=doc, version=1, sha256=plan.digest, prompt=plan.payload["input"]["prompt"],
                      scenario=plan.payload["scenario"], job_id=None)
        external = _stage(plan.payload) == meta_video.STAGE
        if external:
            result.update(mode="META", estimate_micros=muse.META_ESTIMATE.amount_micros, actual_micros=None)
        if not job:
            if archived:
                daily.fail("MUSE_WORKFLOW_CHANGED")
            return result
        if job.payload != _payload(account, slug, plan, conn=conn):
            daily.fail("MUSE_BINDING_CHANGED")
        call = _call(conn, account, job.id)
        if call and not _matches(call, job, plan.payload["input"]):
            daily.fail("MUSE_BINDING_CHANGED")
        op = (call.provider_meta or {}).get("id") if call else None
        if op and not _accepted(conn, job, op):
            daily.fail("MUSE_OPERATION_CHANGED")
        events = meta_video.EVENTS if external else "muse_mock"
        counts = Counter(conn.scalars(select(AuditLog.action).where(AuditLog.entity_type == events,
                         AuditLog.entity_id == job.id)))
        data = job.result or {}
        phase = data.get("phase", "QUEUED")
        wait = _poll_wait(job) if op and not data.get("review") else None
        if wait:
            phase = "POLLING"
        elif phase == "SOURCE_CONFLICT":
            phase = "CHECK_REQUIRED"
        elif call and not op:
            phase = "SUBMITTING" if job.state == "RUNNING" and call.state == "SUBMITTING" else "OUTCOME_UNKNOWN"
        elif op and not data.get("review") and job.state in ("FAILED", "CANCELLED", "DEAD_LETTER"):
            phase = "CHECK_REQUIRED"
        _check_result(conn, account, job, data, history=archived)
        reason = _blocking_reason(job, call, op, phase, plan.payload["input"])
        if external and phase == "CHECK_REQUIRED" and op and not data.get("review"):
            reason = "DELIVERY_UNVERIFIED"
        if (not archived and job.stage == STAGE and "server_id" not in plan.payload and plan.payload["scenario"] == "normal"
                and job.state == "COMPLETED" and phase == "READY"):
            result["external_offer"] = meta_video.offer(conn, settings, account, plan, job)
        recheck_info = None
        if (not archived and not external and op and job.state == "FAILED" and job.last_error == "PermanentJobError: MUSE_POLL_TIMEOUT"
                and data.get("phase") == "POLLING"):
            recheck_info = _recheck_window(job, call, plan.payload["input"])
        return {**result, "job_id": job.id, "state": job.state, "phase": phase, "operation_id": op,
                "recheck": recheck_info,
                **({"blocking_reason": reason} if reason else {}),
                "poll_wait": wait,
                "counts": {k: counts[k] for k in ("create", "status", "content")},
                "source_sha256": data.get("source_sha256"), "review": data.get("review"),
                "master": data.get("master") if job.state == "COMPLETED" else None}


def _bound(conn, ctx):
    daily._fenced(conn, ctx.lease)
    p = ctx.payload
    account = daily._account(conn, p["slug"])
    plan = _plan(conn, account, p["doc"])
    job = conn.execute(select(jobs).where(jobs.c.id == ctx.lease.job_id)).one()
    if (job.payload != p or job.stage != _stage(plan.payload) or job.account_id != account or account != p["account"]
            or p != _payload(account, p["slug"], plan, conn=conn)
            or job.idempotency_key != _key(account, plan.payload)):
        daily.fail("MUSE_BINDING_CHANGED")
    return job, plan.payload["input"]


def _accepted(conn, job, operation):
    if job.stage == meta_video.STAGE:
        return meta_video.accepted(conn, job, operation)
    # The simulator owns the acceptance receipt independently of the client's operation ID.
    # An unacknowledged ID cannot be recovered by looking in this journal.
    receipt = conn.execute(select(AuditLog.detail).where(
        AuditLog.entity_type == "muse_mock", AuditLog.entity_id == job.id,
        AuditLog.action == "create")).scalar_one_or_none()
    return receipt == {"binding": hash_payload([job.account_id, job.idempotency_key, operation])}


def _provider(ctx, tools, inputs, *, before_create=None) -> MediaGenerationProvider:
    if ctx.lease.stage == meta_video.STAGE:
        return meta_video.provider(ctx, inputs)

    def record(event, operation):
        with write_transaction(ctx.engine) as conn:
            job, _ = _bound(conn, ctx)
            detail = {"binding": hash_payload([job.account_id, job.idempotency_key, operation])}
            audit.record(conn, actor="worker:muse", action=event, entity_type="muse_mock",
                         entity_id=job.id, detail=detail)
            return event == "create" or _accepted(conn, job, operation)
    if "server_id" in ctx.payload:
        with ctx.engine.connect() as conn:
            job, current = _bound(conn, ctx)
            if current != inputs:
                daily.fail("MUSE_BINDING_CHANGED")
            server = _server(conn, job.account_id, job.payload["server_id"]).payload
        transport = muse.simulator(ctx, tools, inputs, record, server=server, request_key=job.idempotency_key)
        return server_video.ServerVideo(server, transport, job.idempotency_key, before_create=before_create)
    return muse.MuseVideo(muse.simulator(ctx, tools, inputs, record), before_create=before_create)


def _session():
    # The supervisor outlives individual CPU workers. Only used by the restart simulation.
    parent = psutil.Process().parent()
    return hash_payload([parent.pid, parent.create_time()])


def _resume_call(conn, job, inputs):
    # A worker may have exited after committing the receipt but before Queue.fail.
    call = _call(conn, job.account_id, job.id)
    if "local_probe" in (job.result or {}) or (call and (call.success or call.output_sha256 is not None)):
        daily.fail("MUSE_OPERATION_CHANGED")
    if ("invalid_media_call_id" in (job.result or {})
            or (call and call.error_class == FailureKind.INVALID_OUTPUT.value)):
        op = (call.provider_meta or {}).get("id") if call else None
        if (op and _invalid_media(job, call, inputs) and _matches(call, job, inputs)
                and _accepted(conn, job, op)):
            raise PermanentJobError("MUSE_MEDIA_MISMATCH")
        daily.fail("MUSE_OUTCOME_UNKNOWN")
    if call and job.stage == meta_video.STAGE and call.state != "SUBMITTING":
        raise PermanentJobError("META_DELIVERY_UNVERIFIED")
    if call and call.state == "DEFINITE_FAILURE":
        raise PermanentJobError("MUSE_PROVIDER_FAILED")
    return call


def _operation_scope(conn, job):
    # Neither the account nor the model is part of the GET route.
    if "server_id" not in job.payload:
        return muse.PROVIDER, None
    profile = _server(conn, job.account_id, job.payload["server_id"])
    return server_video.PROVIDER, profile.payload["origin"]


def _operation_conflict(conn, job, operation):
    """Prove disjoint scopes inside the acknowledgment transaction, including for legacy calls."""
    matches = conn.execute(select(calls).where(calls.c.role == ROLE,
                           calls.c.provider_meta["id"].as_string() == operation)).all()
    if not matches:
        return False
    scope = _operation_scope(conn, job)
    for call in matches:
        old = conn.execute(select(jobs).where(jobs.c.id == call.job_id, jobs.c.account_id == call.account_id,
                                             jobs.c.stage == STAGE)).one_or_none()
        if not old or not isinstance(old.payload, dict) or not isinstance(old.payload.get("doc"), str):
            return True
        try:
            plan = _plan(conn, old.account_id, old.payload["doc"])
            if (old.payload != _payload(old.account_id, old.payload["slug"], plan, conn=conn)
                    or old.idempotency_key != _key(old.account_id, plan.payload)
                    or not _matches(call, old, plan.payload["input"]) or not _accepted(conn, old, operation)
                    or _operation_scope(conn, old) == scope):
                return True
        except (review.ReviewError, KeyError, TypeError):
            return True
    return False


def _submitting_mock(conn, ctx, inputs, cid):
    job, current = _bound(conn, ctx)
    call = _call(conn, job.account_id, job.id)
    if (current != inputs or not call or call.id != cid or call.request_id != cid
            or not _matches(call, job, inputs) or call.state != "SUBMITTING" or call.provider_meta is not None
            or call.success or call.finished_at or call.error_class or call.output_sha256 is not None
            or call.prompt_sha256 != sha256_hex(inputs["prompt"].encode()) or not _billing_ok(job, call)):
        daily.fail("MUSE_OPERATION_CHANGED")
    return job


def _dispatch(ctx, tools):
    from factory.backend.services import video_workflow

    with write_transaction(ctx.engine) as conn:
        job, inputs = _bound(conn, ctx)
        call = _resume_call(conn, job, inputs)
        if call:
            if job.stage == meta_video.STAGE and call.provider_meta is None:
                # The previous lease may have sent the request. Commit the unknown
                # outcome before stopping the job, without granting a second POST.
                if (not _matches(call, job, inputs) or call.finished_at or call.error_class
                        or call.prompt_sha256 != sha256_hex(inputs["prompt"])):
                    daily.fail("MUSE_OPERATION_CHANGED")
                meta_video.rights_reference(conn, job)
                conn.execute(calls.update().where(calls.c.id == call.id).values(
                    state="OUTCOME_UNKNOWN", error_class="INTERRUPTED", finished_at=utcnow()))
                return None
            # Reclaim rewrites last_error. Only the exact pair committed at acknowledgment
            # can restore the conflict. A missing ID or BAD_RESPONSE alone is ambiguous.
            if "conflict_call_id" in (job.result or {}):
                if (job.result == _conflict_result(call.id) and _conflict_call(call)
                        and _matches(call, job, inputs)):
                    raise PermanentJobError("MUSE_OPERATION_CONFLICT")
                daily.fail("MUSE_OUTCOME_UNKNOWN")
            meta = call.provider_meta or {}
            if (not meta.get("id") or not _accepted(conn, job, meta["id"])
                    or not _matches(call, job, inputs)):
                daily.fail("MUSE_OUTCOME_UNKNOWN")
            # The worker may have committed the timeout just before losing its
            # lease. Preserve the receipt and the user's one explicit check.
            if call.state == "OUTCOME_UNKNOWN" and call.error_class == "TIMEOUT":
                raise PermanentJobError("MUSE_POLL_TIMEOUT")
            return meta
        if job.result:
            daily.fail("MUSE_LEDGER_CHANGED")
        if job.stage == STAGE:
            video_workflow.check_dispatch(conn, job)
        now, cid = utcnow(), new_ulid()
        external = job.stage == meta_video.STAGE
        billing = meta_video.reservation(conn, ctx.settings, job) if external else dict(
            owner_scope="GLOBAL", global_reason="Offline Studio rehearsal", estimated_cost_currency="USD",
            estimated_cost_micros=0, actual_cost_currency="USD", actual_cost_micros=0)
        conn.execute(calls.insert().values(id=cid, provider=_provider_id(job), model=inputs["model"],
            role=meta_video.ROLE if external else ROLE,
            account_id=job.account_id, job_id=job.id, subject_key=job.idempotency_key, request_id=cid,
            request_sha256=hash_payload(inputs),
            prompt_sha256=sha256_hex(inputs["prompt"].encode()), state="SUBMITTING", success=False,
            created_at=now, submitted_at=now, **billing))
    # Crash here, or an ambiguous response: neither reclaim nor Retry may create again.
    ctx.check_cancelled()
    if external:
        try:
            operation = _provider(ctx, tools, inputs).create(inputs, "")
        except (ResultError, review.ReviewError):
            operation = None
        return meta_video.finish_create(ctx, inputs, cid, operation)

    def before_create(_request):
        # The heartbeat may lag cancellation. Serialize this final check with
        # Queue.cancel on SQLite, then release the lock before transport I/O.
        with write_transaction(ctx.engine) as conn:
            current = _submitting_mock(conn, ctx, inputs, cid)
            video_workflow.check_dispatch(conn, current)
        ctx.check_cancelled()

    provider = _provider(ctx, tools, inputs, before_create=before_create)
    try:
        operation = provider.create(inputs, "")
    except ResultError:
        with write_transaction(ctx.engine) as conn:
            _bound(conn, ctx)
            conn.execute(calls.update().where(calls.c.id == cid).values(state="OUTCOME_UNKNOWN",
                         finished_at=utcnow(), error_class="TRANSPORT"))
        daily.fail("MUSE_OUTCOME_UNKNOWN")
    meta = {"id": operation, "session": _session()}
    with write_transaction(ctx.engine) as conn:
        job = _submitting_mock(conn, ctx, inputs, cid)
        if not _accepted(conn, job, operation):
            daily.fail("MUSE_OPERATION_CHANGED")
        conflict = _operation_conflict(conn, job, operation)
        if conflict:
            conn.execute(calls.update().where(calls.c.id == cid).values(
                state="OUTCOME_UNKNOWN", finished_at=utcnow(), error_class="BAD_RESPONSE"))
            conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=_conflict_result(cid)))
        else:
            conn.execute(calls.update().where(calls.c.id == cid).values(provider_meta=meta))
    if conflict:
        daily.fail("MUSE_OPERATION_CONFLICT")
    return meta


def _review_source(conn, account, job, ref, *, history=False):
    source = conn.execute(select(Artifact.__table__).where(
        Artifact.id == job.result.get("source_id", job.id), Artifact.account_id == account
    )).mappings().one_or_none()
    if source is None:
        daily.fail("MUSE_SOURCE_CHANGED")
    origin = _origin(conn, account, job, source, ref["run_id"], history=history)
    edit = conn.execute(select(EditDocumentVersion.payload, EditDocumentVersion.payload_sha256)
        .join(ContentItem, ContentItem.id == EditDocumentVersion.content_item_id)
        .where(ContentItem.account_id == account, ContentItem.id == ref["item_id"],
               ContentItem.pipeline_run_id == ref["run_id"], ContentItem.selection_source == editdoc.WHOLE_SOURCE,
               ContentItem.current_edit_version_id == EditDocumentVersion.id, EditDocumentVersion.account_id == account,
               EditDocumentVersion.id == ref["edit_version_id"], EditDocumentVersion.version_no == 1,
               EditDocumentVersion.source_artifact_id == source["id"],
               EditDocumentVersion.kind == editdoc.WHOLE_KIND)).one_or_none()
    if (edit is None or editdoc.payload_sha256(edit.payload) != edit.payload_sha256
            or edit.payload.get("origin") != origin
            or edit.payload.get("source") != {"artifact_id": source["id"], "sha256": source["sha256"]}):
        daily.fail("MUSE_MASTER_CHANGED")
    return source, edit.payload_sha256


def _check_result(conn, account, job, data, *, history=False):
    """Never project a partial or mixed saved Review link, including on worker reclaim."""
    ready = data.get("phase") == "READY"
    if not ready and data.get("phase") != "MASTER":
        if "review" in data or "master" in data or job.state == "COMPLETED":
            daily.fail("MUSE_MASTER_CHANGED")
        return
    ref, pin = data.get("review"), data.get("master")
    if (not isinstance(ref, dict) or set(ref) != {"run_id", "item_id", "edit_version_id"}
            or not all(isinstance(value, str) and value for value in ref.values())
            or (ready and (not isinstance(pin, dict) or set(pin) != {"id", "sha256"}
                           or not all(isinstance(value, str) and value for value in pin.values())))
            or (not ready and ("master" in data or job.state == "COMPLETED"))):
        daily.fail("MUSE_MASTER_CHANGED")
    source, edit_hash = _review_source(conn, account, job, ref, history=history)
    if pin and not conn.scalar(select(Artifact.id).where(
            Artifact.id == pin["id"], Artifact.account_id == account, Artifact.sha256 == pin["sha256"],
            Artifact.content_item_id == ref["item_id"], Artifact.pipeline_run_id == ref["run_id"],
            Artifact.state == "COMPLETE", Artifact.derived_from_id == source["id"],
            Artifact.artifact_class == master.ARTIFACT_CLASS, Artifact.media_type == master.MEDIA_TYPE,
            Artifact.producer[("params", "edit_payload_sha256")].as_string() == edit_hash)):
        daily.fail("MUSE_MASTER_CHANGED")


def _reuse_owner(conn, job, source):
    if job.stage == meta_video.STAGE:
        daily.fail("MUSE_SOURCE_CONFLICT")
    _source_owner(conn, job.account_id, source)


def _source_owner(conn, account, source, *, history=False):
    """Only original simulator bytes with an unchanged, independently accepted grant."""
    owner = conn.execute(select(jobs).where(jobs.c.id == source["id"], jobs.c.account_id == account,
                         jobs.c.stage == STAGE)).one_or_none()
    if (not owner or (owner.result or {}).get("source_id", owner.id) != owner.id
            or not (owner.result or {}).get("review")):
        daily.fail("MUSE_SOURCE_CONFLICT")
    owner_ref = owner.result["review"]
    if not isinstance(owner_ref, dict) or not isinstance(owner_ref.get("run_id"), str):
        daily.fail("MUSE_SOURCE_CONFLICT")
    _receipt(conn, account, owner, source, owner_ref["run_id"], history=history)


def _origin(conn, account, job, source, run_id, *, history=False):
    expected = _receipt(conn, account, job, source, run_id, history=history)
    if source["id"] != job.id:
        _source_owner(conn, account, source, history=history)
    return expected


def _receipt(conn, account, job, source, run_id, *, history=False):
    p, state = job.payload, job.result
    plan = _plan(conn, account, p["doc"], history=history)
    call = _call(conn, account, job.id)
    run = conn.execute(select(PipelineRun.client_request_id, PipelineRun.config_snapshot).where(
        PipelineRun.account_id == account, PipelineRun.id == run_id,
        PipelineRun.source_artifact_id == source["id"])).one_or_none()
    expected = {"method": _method(job), "job_id": job.id, "recipe_sha256": plan.digest}
    if (job.stage != _stage(plan.payload) or job.account_id != account or p != _payload(account, p["slug"], plan, conn=conn)
            or source["account_id"] != account or not call or not (call.provider_meta or {}).get("id")
            or job.idempotency_key != _key(account, plan.payload) or call.state != "SUCCESS"
            or not _matches(call, job, plan.payload["input"]) or not call.success
            or call.output_sha256 != source["sha256"] or source["state"] != "COMPLETE"
            or source["artifact_class"] != "SOURCE_LOCAL" or source["producer_key"] != f"muse:{source['id']}"
            or source["rights_version"] != 1
            or source["rights_class"] != ("LICENSED" if job.stage == meta_video.STAGE else "OWN")
            or (job.stage == meta_video.STAGE and (source["id"] != job.id or
                source["rights_evidence_note"] != meta_video.rights_reference(conn, job)))
            or (source["id"] == job.id and source["producer"] != {
                "method": _method(job), "operation_id": call.provider_meta["id"], "job_id": job.id})
            or not _accepted(conn, job, call.provider_meta["id"])
            or not state or state.get("source_id", job.id) != source["id"] or not run
            or state.get("source_sha256") != source["sha256"] or (state.get("review") or {}).get("run_id") != run_id
            or run.client_request_id != f"whole-{job.id}" or run.config_snapshot.get("whole") != expected):
        daily.fail("MUSE_SOURCE_CHANGED")
    return expected


def check_origin(conn, account, payload, source, run_id):
    job = conn.execute(select(jobs).where(jobs.c.id == payload["origin"]["job_id"],
                       jobs.c.stage.in_((STAGE, meta_video.STAGE)),
                       jobs.c.account_id == account)).one_or_none()
    if not job or payload["origin"] != _origin(conn, account, job, source, run_id):
        daily.fail("MUSE_SOURCE_CHANGED")


def _fail_io(ctx, exc, code):
    """Keep the original retry classification without persisting an OS path."""
    ctx.check_cancelled()
    if classify(exc) == ErrorClass.TRANSIENT:
        raise TransientJobError(code) from None
    raise PermanentJobError(code) from None


def _reject_meta(ctx, inputs, op):
    # Provider output and local acceptance are different facts. Never infer a refund.
    ctx.check_cancelled()
    with write_transaction(ctx.engine) as conn:
        job, call = _pending_delivery(conn, ctx, inputs, op)
        conn.execute(calls.update().where(calls.c.id == call.id).values(
            state="OUTCOME_UNKNOWN", success=False, finished_at=utcnow(), error_class="BAD_RESPONSE"))
        conn.execute(jobs.update().where(jobs.c.id == job.id).values(
            result={"phase": "CHECK_REQUIRED", "unverified_call_id": call.id}))
    raise PermanentJobError("META_DELIVERY_UNVERIFIED") from None


def _attach(ctx, tools, paths, inputs, op):
    provider = _provider(ctx, tools, inputs)
    # The progress directory uses only the timestamp prefix of the lease.
    # Two quick attempts may share it. Give the received file a separate suffix.
    attempt = ctx.lease.token[:8] + sha256_hex(ctx.lease.token.encode())[:16]
    prompt_hash = sha256_hex(inputs["prompt"].encode())
    try:
        target = _received_path(ctx, attempt)
        receipt = provider.receive(op, inputs, prompt_hash, target, tools.ffprobe)
    except OSError as exc:
        if ctx.lease.stage == meta_video.STAGE:
            _reject_meta(ctx, inputs, op)
        _fail_io(ctx, exc, "MUSE_RECEIVE_IO")
    except muse.PollLater:
        raise
    except (muse.OperationFailed, muse.MediaMismatch) as exc:
        if ctx.lease.stage == meta_video.STAGE:
            _reject_meta(ctx, inputs, op)
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            job, call = _attachment_call(conn, ctx, inputs, op)
            state = job.result or {}
            if state.get("phase") == "RECHECK_STARTED" and state.get("recheck_id") == op:
                expected = ("OUTCOME_UNKNOWN", "TIMEOUT")
            elif state.get("phase") in (None, "WAIT_RESTART", "POLLING") and "recheck_id" not in state:
                expected = ("SUBMITTING", None)
            else:
                daily.fail("MUSE_OPERATION_CHANGED")
            # Only the free simulator has known billing. A failed video alone
            # cannot release a paid reservation or establish the actual charge.
            reported_by = exc.provider if isinstance(exc, muse.OperationFailed) else provider.provider
            if (call.provider != reported_by or call.provider not in (muse.PROVIDER, server_video.PROVIDER)
                    or (call.actual_cost_micros, call.actual_cost_currency) != (0, "USD")
                    or call.prompt_sha256 != prompt_hash or call.output_sha256 is not None
                    or (call.state, call.error_class) != expected):
                daily.fail("MUSE_OPERATION_CHANGED")
            if isinstance(exc, muse.MediaMismatch):
                if call.request_id != call.id or (call.finished_at is None) != (call.state == "SUBMITTING"):
                    daily.fail("MUSE_OPERATION_CHANGED")
                # The download completed. Remember the local validation result even
                # when it replaces a timeout during the one explicit check.
                outcome, kind = "OUTCOME_UNKNOWN", FailureKind.INVALID_OUTPUT
                conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=_media_result(call.id)))
            else:
                outcome, kind = "DEFINITE_FAILURE", exc.kind
            conn.execute(calls.update().where(calls.c.id == call.id).values(
                state=outcome, success=False, finished_at=utcnow(), error_class=kind.value))
        raise PermanentJobError(str(exc)) from None
    except ResultError:
        if ctx.lease.stage == meta_video.STAGE:
            _reject_meta(ctx, inputs, op)
        raise
    return _admit(ctx, tools, paths, inputs, op, receipt, attempt)


def _stage_delivery(ctx, paths, existing, data, receipt, *, recovering):
    """Only an already pinned, new source can use the one local recovery in _local_review."""
    try:
        whole_review._stage_file(paths, ctx.payload["account"], ctx.lease.job_id, existing, data, receipt)
    except OSError as exc:
        ctx.check_cancelled()
        # A sharing/lock violation differs from a permanent access denial. Never
        # put an OS error containing a local path into the queue or worker log.
        code = getattr(exc, "winerror", None)
        if exc.errno == errno.ENOSPC or code in (39, 112):
            reason = "MUSE_STAGE_NO_SPACE"
        elif code in (32, 33):
            reason = "MUSE_STAGE_LOCKED"
        else:
            # Preserve the queue's existing handling of other I/O errors.
            if not recovering and isinstance(exc, (TimeoutError, ConnectionError)):
                raise TransientJobError("MUSE_STAGE_IO") from None
            raise PermanentJobError("MUSE_STAGE_IO") from None
        if recovering or existing is not None:
            raise PermanentJobError(reason) from None
        raise TransientJobError(reason) from None


def _admit(ctx, tools, paths, inputs, op, receipt, attempt=None):
    ctx.check_cancelled()
    pinned = attempt is None
    try:
        if not pinned:
            existing, data = _pin_delivery(ctx, inputs, op, receipt, attempt)
            pinned = True
            if not existing:
                _source_path(paths, ctx.payload["account"], ctx.lease.job_id)
            _stage_delivery(ctx, paths, existing, data, receipt, recovering=False)
        return _local_review(ctx, tools, paths, inputs, op, receipt, resume=attempt is None)
    except OSError as exc:
        # A source can become unreadable after the move, including on resume
        # when the existing file skips _stage_delivery entirely.
        _fail_io(ctx, exc, "MUSE_LOCAL_IO")
    except review.ReviewError as exc:
        if exc.code not in ("MUSE_SOURCE_CONFLICT", "WHOLE_SOURCE_CHANGED", "MUSE_SOURCE_CHANGED"):
            raise
        # The provider completed. Keep local rejection separate and durable, even
        # if the worker exits before Queue can commit its terminal state.
        with write_transaction(ctx.engine) as conn:
            if pinned:
                job, _ = _delivery_call(conn, ctx, inputs, op, receipt)
            else:
                job, call = _pending_delivery(conn, ctx, inputs, op)
                _finish_delivery(conn, call, receipt)
            conn.execute(jobs.update().where(jobs.c.id == job.id).values(result={"phase": "SOURCE_CONFLICT"}))
            audit.record(conn, actor="worker:muse", action="muse.source.blocked", entity_type="job",
                         entity_id=job.id, detail={"reason": exc.code})
        raise PermanentJobError("MUSE_SOURCE_CONFLICT") from None


def _attachment_call(conn, ctx, inputs, op, *, delivered=False):
    job, current = _bound(conn, ctx)
    call = _call(conn, job.account_id, job.id)
    if ((job.result or {}).get("review") or current != inputs or not call or call.success != delivered
            or (call.provider_meta or {}).get("id") != op or not _accepted(conn, job, op)
            or not _matches(call, job, inputs)):
        daily.fail("MUSE_OPERATION_CHANGED")
    return job, call


def _billing_ok(job, call):
    if job.stage == meta_video.STAGE:
        return meta_video.billing_matches(call, job)
    return (call.actual_cost_micros, call.actual_cost_currency) == (0, "USD")


def _pending_delivery(conn, ctx, inputs, op):
    job, call = _attachment_call(conn, ctx, inputs, op)
    state = job.result or {}
    manual = state.get("phase") == "RECHECK_STARTED" and state.get("recheck_id") == op
    expected = ("OUTCOME_UNKNOWN", "TIMEOUT") if manual else ("SUBMITTING", None)
    if ((not manual and (state.get("phase") not in (None, "WAIT_RESTART", "POLLING") or "recheck_id" in state))
            or (call.state, call.error_class) != expected or call.output_sha256 is not None
            or (call.finished_at is not None) != manual
            or call.request_id != call.id or call.prompt_sha256 != sha256_hex(inputs["prompt"].encode())
            or not _billing_ok(job, call)):
        daily.fail("MUSE_OPERATION_CHANGED")
    return job, call


def _finish_delivery(conn, call, receipt):
    # Delivery and admission to Review are separate. A local timeout cannot
    # undo a verified receipt or authorize another GET.
    conn.execute(calls.update().where(calls.c.id == call.id).values(
        state="SUCCESS", success=True, output_sha256=receipt["sha256"], finished_at=utcnow(), error_class=None))


def _probe_state(job, call, op, receipt, source_id, retry, attempt=None):
    # Private to this job. Never resume from an arbitrary stored path or a digest alone.
    binding = [job.id, job.payload, call.id, op, receipt, source_id, retry]
    state = {"local_probe": receipt, "operation_id": op, "source_id": source_id, "probe_retry": retry}
    if attempt is not None:
        if (retry or source_id != job.id or not isinstance(attempt, str)
                or not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{8}[0-9a-f]{16}", attempt)):
            daily.fail("MUSE_OPERATION_CHANGED")
        state["delivery_attempt"] = attempt
        binding.append(attempt)
    return dict(state, binding=hash_payload(binding))


def _received_path(ctx, attempt):
    directory = progress.attempt_dir(ctx.settings, ctx.lease.job_id, attempt)
    target = directory / f"received-{attempt[8:]}.mp4"
    if target.resolve() != ctx.settings.data_dir.resolve() / "temp" / ctx.lease.job_id / attempt[:8] / target.name:
        daily.fail("WHOLE_SOURCE_CHANGED")
    return target


def _received_bytes(ctx, attempt, receipt):
    try:
        path = _received_path(ctx, attempt)
        if not path.is_file() or not 0 < receipt["size_bytes"] == path.stat().st_size <= muse.MAX_BYTES:
            daily.fail("WHOLE_SOURCE_CHANGED")
        with path.open("rb") as handle:
            data = handle.read(receipt["size_bytes"] + 1)
    except OSError:
        daily.fail("WHOLE_SOURCE_CHANGED")
    if len(data) != receipt["size_bytes"] or sha256_hex(data) != receipt["sha256"]:
        daily.fail("WHOLE_SOURCE_CHANGED")
    return data


def _pin_delivery(ctx, inputs, op, receipt, attempt):
    # Bind the verified response before staging it. No media I/O under this writer.
    data = _received_bytes(ctx, attempt, receipt)
    ctx.check_cancelled()
    with write_transaction(ctx.engine) as conn:
        job, call = _pending_delivery(conn, ctx, inputs, op)
        existing = whole_review._source(conn, job.account_id, receipt["sha256"])
        if existing:
            _reuse_owner(conn, job, existing)
        pending = _probe_state(job, call, op, receipt, existing["id"] if existing else job.id, False,
                               None if existing else attempt)
        _finish_delivery(conn, call, receipt)
        conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=pending))
    return existing, data


def _delivery_call(conn, ctx, inputs, op, receipt):
    job, call = _attachment_call(conn, ctx, inputs, op, delivered=True)
    state = job.result or {}
    if (not isinstance(receipt, dict) or set(receipt) != {"sha256", "size_bytes"}
            or not isinstance(state.get("source_id"), str)
            or type(receipt["size_bytes"]) is not int or not 0 < receipt["size_bytes"] <= muse.MAX_BYTES
            or call.state != "SUCCESS" or not call.finished_at or call.error_class is not None
            or call.request_id != call.id or call.prompt_sha256 != sha256_hex(inputs["prompt"].encode())
            or not _billing_ok(job, call)
            or not call.output_sha256 or call.output_sha256 != receipt["sha256"]
            or type(state.get("probe_retry")) is not bool
            or state != _probe_state(job, call, op, receipt, state["source_id"], state["probe_retry"],
                                     state.get("delivery_attempt"))):
        daily.fail("MUSE_OPERATION_CHANGED")
    return job, call


def _source_path(paths, account, source_id):
    rel = paths.source_rel_path(source_id, ".mp4")
    staged = paths.resolve_rel(account, rel)
    if staged != paths.account_dir(account) / rel:
        daily.fail("MUSE_SOURCE_CHANGED")
    return staged


def _checked_source(paths, account, source_id, receipt):
    staged = _source_path(paths, account, source_id)
    whole_review._check_file(staged, receipt)
    return staged


def _resume_staging(ctx, paths, inputs, op, receipt, job, pin, existing):
    # A same-account source may have won since the original delivery. Verify
    # our bytes independently, but never rebuild a winner or a prior grant.
    account = job.account_id
    attempt = job.result.get("delivery_attempt")
    if attempt and not _source_path(paths, account, job.id).exists():
        data = _received_bytes(ctx, attempt, receipt)
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            current, call = _delivery_call(conn, ctx, inputs, op, receipt)
            if current.result != pin or conn.scalar(select(Artifact.id).where(Artifact.id == job.id)):
                daily.fail("MUSE_SOURCE_CHANGED")
            # An import may have committed while reading the received file.
            # Never switch away from a source already selected for this retry.
            winner = whole_review._source(conn, account, receipt["sha256"])
            if existing is not None and existing != winner:
                daily.fail("MUSE_SOURCE_CHANGED")
            if winner:
                _reuse_owner(conn, current, winner)
                if existing is None:
                    pin = _probe_state(current, call, op, receipt, winner["id"], True)
                    conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=pin))
                return pin, winner
        _stage_delivery(ctx, paths, None, data, receipt, recovering=True)
    elif pin["source_id"] != job.result["source_id"]:
        _checked_source(paths, account, job.id, receipt)
    return pin, existing


def _local_review(ctx, tools, paths, inputs, op, receipt, *, resume):
    account = ctx.payload["account"]
    # One more local probe total, whether the first timed out or its lease was reclaimed.
    # A concurrent same-account import may separately win once while we probe.
    retry = resume
    for _ in range(3):
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            job, call = _delivery_call(conn, ctx, inputs, op, receipt)
            existing = whole_review._source(conn, account, receipt["sha256"])
            source_id = job.result["source_id"]
            if existing:
                if existing["id"] != source_id and source_id != job.id:
                    daily.fail("MUSE_SOURCE_CHANGED")
                _reuse_owner(conn, job, existing)
                source_id = existing["id"]
            elif source_id != job.id:
                daily.fail("MUSE_SOURCE_CHANGED")
            if retry and job.result["probe_retry"]:
                raise PermanentJobError("MUSE_LOCAL_PROBE_INTERRUPTED")
            # Consume the exact previous delivery before any recovery I/O.
            pin = _probe_state(job, call, op, receipt, source_id, retry or job.result["probe_retry"])
            if pin != job.result:
                conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=pin))
        if retry:
            pin, existing = _resume_staging(ctx, paths, inputs, op, receipt, job, pin, existing)
            source_id = pin["source_id"]
        elif source_id != job.result["source_id"]:
            _checked_source(paths, account, job.id, receipt)
        rel = paths.source_rel_path(source_id, ".mp4")
        if existing and existing["rel_path"] != rel:
            daily.fail("MUSE_SOURCE_CHANGED")
        staged = _checked_source(paths, account, source_id, receipt)
        ctx.report_progress(deadline_in_s=180)
        try:
            media = whole_review._probe_source(tools, staged)
        except review.ReviewError as exc:
            with ctx.engine.connect() as conn:
                _delivery_call(conn, ctx, inputs, op, receipt)
            if exc.code != "WHOLE_SOURCE_PROBE_TIMEOUT" or pin["probe_retry"]:
                raise
            retry = True
            continue
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            job, call = _delivery_call(conn, ctx, inputs, op, receipt)
            if job.result != pin:
                daily.fail("MUSE_OPERATION_CHANGED")
            winner = whole_review._source(conn, account, receipt["sha256"])
            if existing is None and winner is not None:
                retry = False
                continue
            if winner != existing:
                daily.fail("MUSE_SOURCE_CHANGED")
            # The file can change while waiting for the writer. Only rehash
            # the bounded source here, never run the media probe under lock.
            _checked_source(paths, account, source_id, receipt)
            ctx.check_cancelled()
            daily._fenced(conn, ctx.lease)
            return _bind_source(conn, job, call, existing, rel, media, receipt, inputs)
    daily.fail("MUSE_SOURCE_CHANGED")


def _bind_source(conn, job, call, existing, rel, media, receipt, inputs):
    account, job_id, op = job.account_id, job.id, call.provider_meta["id"]
    now, digest = utcnow(), receipt["sha256"]
    external = job.stage == meta_video.STAGE
    classification = "LICENSED" if external else "OWN"
    evidence = meta_video.rights_reference(conn, job) if external else f"Local simulation {op}"
    if existing is None:
        source_id = job_id
        conn.execute(Artifact.__table__.insert().values(
            id=job_id, account_id=account, artifact_class="SOURCE_LOCAL", state="COMPLETE",
            producer_key=f"muse:{job_id}", producer={"method": _method(job), "job_id": job_id, "operation_id": op},
            rel_path=rel, sha256=digest, size_bytes=receipt["size_bytes"], time_domain="SOURCE",
            original_name="meta-video.mp4" if external else "server-mock.mp4" if "server_id" in job.payload else "muse-mock.mp4",
            media_info=media, retention_class="KEEP_WITH_RUN",
            rights_class=classification, rights_version=1,
            rights_basis="Operator license for local Review" if external else "Self-generated test signal for offline Review",
            rights_evidence_note=evidence, rights_attested_by="ui", rights_attested_at=now))
        audit.record(conn, actor="ui", action="rights.attested", entity_type="artifact", entity_id=job_id,
                     detail={"class": classification, "version": 1})
    else:
        _reuse_owner(conn, job, existing)
        source_id = existing["id"]
        if (existing["media_info"] != media or existing["size_bytes"] != receipt["size_bytes"]
                or existing["rel_path"] != rel or source_id == job_id):
            daily.fail("MUSE_SOURCE_CHANGED")
        audit.record(conn, actor="worker:muse", action="muse.source.reused", entity_type="job", entity_id=job_id,
                     detail={"source_id": source_id, "sha256": digest, "operation_id": op})
    payload = editdoc.validate_whole({
        "schema": editdoc.SCHEMA, "kind": editdoc.WHOLE_KIND, "audio_intent": "AUDIBLE",
        "origin": {"method": _method(job), "job_id": job_id, "recipe_sha256": job.payload["digest"]},
        "source": {"artifact_id": source_id, "sha256": digest},
        "range": {"start_us": 0, "end_us": editdoc.WHOLE_DURATION_US, "time_derivation_algo": editdoc.WHOLE_ALGO},
        "framing": {"policy": "FIT_BLUR"}, "captions": {"enabled": False}})
    title = ("Meta · " if external else "MOCK · ") + inputs["prompt"][:110]
    ref = whole_review.create_whole(conn, account, job_id, title, payload, classification, 1)
    state = {"phase": "MASTER", "source_id": source_id, "review": ref, "source_sha256": digest}
    conn.execute(jobs.update().where(jobs.c.id == job_id).values(result=state))
    return state


def _poll(ctx, tools, paths, inputs, operation, state):
    # Start on the first deferred GET. Time spent in the deliberate WAIT_RESTART
    # rehearsal or waiting for the local Review render is outside this window.
    deadline = state.get("poll_deadline")
    if deadline is not None:
        now = utcnow().timestamp()
        if now >= deadline:
            with write_transaction(ctx.engine) as conn:
                job, call = _attachment_call(conn, ctx, inputs, operation)
                if call.state != "SUBMITTING":
                    daily.fail("MUSE_OPERATION_CHANGED")
                conn.execute(calls.update().where(calls.c.id == call.id).values(
                    state="OUTCOME_UNKNOWN", finished_at=utcnow(), error_class="TIMEOUT"))
            raise PermanentJobError("MUSE_POLL_TIMEOUT")
        # A worker may have died between committing the wait and releasing the lease.
        if state["poll_after"] > now:
            raise ResourceUnavailable("MUSE_POLL_WAIT", retry_after_s=state["poll_after"] - now)
    ctx.check_cancelled()
    try:
        return _attach(ctx, tools, paths, inputs, operation)
    except muse.PollLater as exc:
        now = utcnow().timestamp()
        if deadline is None:
            deadline = now + POLL_WINDOW_S
        after = now + exc.delay_s
        due = min(deadline, after)
        with write_transaction(ctx.engine) as conn:
            job, _ = _bound(conn, ctx)
            conn.execute(jobs.update().where(jobs.c.id == job.id).values(
                result={"phase": "POLLING", "poll_deadline": deadline, "poll_after": due,
                        "recheck_after": after if isfinite(after) else None,
                        "poll_reason": str(exc), "poll_content": exc.content}))
        raise ResourceUnavailable(str(exc), retry_after_s=max(0, due - now)) from None


def _recheck_once(ctx, tools, paths):
    # Claim the one read before I/O. A reclaimed lease must not replay it.
    ctx.check_cancelled()
    with write_transaction(ctx.engine) as conn:
        job, inputs = _bound(conn, ctx)
        call = _resume_call(conn, job, inputs)
        operation = job.result["recheck_id"]
        if (job.result["phase"] != "RECHECK_QUEUED" or not call or not operation
                or (call.provider_meta or {}).get("id") != operation or not _accepted(conn, job, operation)
                or not (_recheck_window(job, call, inputs) or {}).get("eligible")):
            daily.fail("MUSE_RECHECK_BLOCKED")
        conn.execute(jobs.update().where(jobs.c.id == job.id).values(
            result=dict(job.result, phase="RECHECK_STARTED")))
    try:
        return _attach(ctx, tools, paths, inputs, operation)
    except ResultError as exc:
        # A pending response, further throttling or lost GET cannot reopen automatic polling.
        raise PermanentJobError(str(exc)) from None


def _fence_review(conn, ctx, ref):
    current, _ = _bound(conn, ctx)
    if (current.result or {}).get("review") != ref:
        daily.fail("MUSE_MASTER_CHANGED")
    _review_source(conn, current.account_id, current, ref)
    return current


@register(meta_video.STAGE)
@register(STAGE)
def worker(ctx):
    try:
        tools = _tools(ctx.settings)
        paths = MediaPaths(ctx.settings.media_dir)
        with ctx.engine.connect() as conn:
            job, inputs = _bound(conn, ctx)
            state = job.result or {}
            _check_result(conn, job.account_id, job, state)
        if state.get("phase") == "SOURCE_CONFLICT":
            raise PermanentJobError("MUSE_SOURCE_CONFLICT")
        if state.get("phase") == "READY":
            return state
        if "local_probe" in state:
            state = _admit(ctx, tools, paths, inputs, state.get("operation_id"), state.get("local_probe"))
        elif "recheck_id" in state:
            ctx.report_progress(deadline_in_s=180)
            state = _recheck_once(ctx, tools, paths)
        elif not state.get("review"):
            ctx.report_progress(deadline_in_s=180)
            meta = _dispatch(ctx, tools)
            if meta is None:
                raise PermanentJobError("MUSE_OUTCOME_UNKNOWN")
            if ctx.payload["scenario"] == "restart" and meta["session"] == _session():
                with write_transaction(ctx.engine) as conn:
                    _bound(conn, ctx)
                    conn.execute(jobs.update().where(jobs.c.id == job.id).values(result={"phase": "WAIT_RESTART"}))
                raise ResourceUnavailable("MUSE_WAIT_RESTART", retry_after_s=5)
            state = _poll(ctx, tools, paths, inputs, meta["id"], state)
        ctx.check_cancelled()
        ref = state["review"]
        answer = review.request_render(ctx.engine, paths, job.account_id, ref["item_id"],
            edit_version_id=ref["edit_version_id"], tools=tools,
            actor="policy:meta" if job.stage == meta_video.STAGE else "policy:muse-mock",
            fence=lambda conn: _fence_review(conn, ctx, ref))["approval_render"]
        if answer["state"] in ("FAILED", "CANCELLED", "DEAD_LETTER", "UNAVAILABLE"):
            daily.fail("MUSE_MASTER_FAILED")
        if answer["state"] != "READY":
            raise ResourceUnavailable("MUSE_WAIT_MASTER", retry_after_s=3)
        with write_transaction(ctx.engine) as conn:
            current = _fence_review(conn, ctx, ref)
            digest = conn.execute(select(Artifact.sha256).where(Artifact.account_id == job.account_id,
                Artifact.pipeline_run_id == ref["run_id"], Artifact.id == answer["artifact_id"],
                Artifact.state == "COMPLETE")).scalar_one()
            result = dict(state, phase="READY", master={"id": answer["artifact_id"], "sha256": digest})
            _check_result(conn, job.account_id, current, result)
            conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=result))
        return result
    except ResultError as exc:
        if str(exc) == "MUSE_READ_FAILED":
            raise TransientJobError(str(exc)) from None
        raise PermanentJobError(str(exc)) from None
    except review.ReviewError as exc:
        raise PermanentJobError(exc.code) from None
