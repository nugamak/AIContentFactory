"""An account-pinned Studio recipe on the normal CPU worker. No live transport."""
from collections import Counter
from datetime import UTC, datetime
from math import isfinite

import psutil
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes import creative
from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload, new_ulid, sha256_hex, utcnow
from factory.backend.creative import muse
from factory.backend.creative.media_provider import MediaGenerationProvider
from factory.backend.creative.models import CreativeVersion
from factory.backend.creative.replicate_result import ResultError
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, AuditLog, Job, PipelineRun
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in, resume_muse_read_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc, service as review
from factory.backend.services import audit, social_daily as daily, whole_review
from factory.backend.workers.context import ResourceUnavailable
from factory.backend.workers.handlers import register

STAGE = "creative.studio.muse_mock"
KIND = "muse_workflow"
ROLE = "STUDIO_MUSE_MOCK"
POLL_WINDOW_S = 10 * 60
POLL_REASONS = {"MUSE_PENDING": "PENDING", "MUSE_GET_429": "HTTP_429", "MUSE_GET_503": "HTTP_503"}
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


def _key(account, spec):
    # A transport fault selector, a new tab or a second save cannot buy another operation.
    return hash_payload([STAGE, account, spec["input"]])


def save(engine, slug, prompt, scenario):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        if not _connected(conn, account):
            daily.fail("MUSE_CONNECT_FIRST")
        spec = {"schema": "studio.muse/1", "account_id": account, "provider": muse.PROVIDER,
                "input": muse.inputs(" ".join(prompt.split()), "9:16"), "scenario": scenario}
        key = _key(account, spec)
        with Session(conn) as session:
            # One immutable lane per input. The unique account/document PK serializes concurrent saves.
            return creative.append(session, account, KIND, key[:36], 0, spec)


def _plan(conn, account, doc):
    row = conn.execute(select(versions).where(versions.c.kind == KIND, versions.c.account_id == account,
                       versions.c.document_id == doc, versions.c.version == 1)).one_or_none()
    if not row:
        daily.fail("MUSE_WORKFLOW_MISSING", 404)
    spec = row.payload
    if (hash_payload(spec) != row.digest or doc != _key(account, spec)[:36] or spec["account_id"] != account
            or spec["provider"] != muse.PROVIDER or spec["schema"] != "studio.muse/1"
            or spec["input"] != muse.inputs(spec["input"]["prompt"], "9:16")
            or spec["scenario"] not in ("normal", "restart", "lost") or not _connected(conn, account)):
        daily.fail("MUSE_WORKFLOW_CHANGED")
    return row


def start(engine, slug, doc, sha):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        plan = _plan(conn, account, doc)
        if sha != plan.digest or kill_switch_engaged(conn):
            daily.fail("MUSE_START_BLOCKED")
        payload = dict(account=account, slug=slug, doc=doc, digest=sha, scenario=plan.payload["scenario"])
        job = enqueue_in(conn, JobSpec(STAGE, ResourceClass.CPU, payload, account_id=account,
                                      idempotency_key=_key(account, plan.payload), max_attempts=4))
        return {"job_id": job.job_id, "account_id": account}


def _call(conn, account, job_id):
    return conn.execute(select(calls).where(calls.c.account_id == account, calls.c.role == ROLE,
                        calls.c.job_id == job_id)).one_or_none()


def _matches(call, job, inputs):
    return (call.provider == muse.PROVIDER and call.model == muse.MODEL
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
                or plan.digest != sha or job.payload != dict(account=account, slug=slug, doc=doc, digest=sha,
                                                            scenario=plan.payload["scenario"])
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
    if job.state not in ("WAITING_RESOURCE", "RETRY_SCHEDULED") or data.get("phase") != "POLLING":
        return None
    # Older saved waits only have the queue reason. Reclaim can replace that field.
    reason = POLL_REASONS.get(data.get("poll_reason") or job.last_error, "RESUMING")
    if job.state == "RETRY_SCHEDULED" and job.last_error == "TransientJobError: MUSE_READ_FAILED":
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
    return {"reason": reason, "content": data.get("poll_content") is True and reason in ("HTTP_429", "HTTP_503"),
            "timing": timing, "next_poll_at": due.isoformat() if timing in ("DUE", "SCHEDULED") else None,
            "deadline_at": deadline.isoformat()}


def read(engine, slug, doc=None):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        result = dict(account_id=account, connected=_connected(conn, account), mode="MOCK")
        if not doc:
            rows = conn.execute(select(versions).where(versions.c.account_id == account, versions.c.kind == KIND)
                                .order_by(versions.c.document_id))
            return {**result, "plans": [{"id": r.document_id, "prompt": r.payload["input"]["prompt"]} for r in rows]}
        plan = _plan(conn, account, doc)
        job = conn.execute(select(jobs).where(jobs.c.account_id == account, jobs.c.stage == STAGE,
                           jobs.c.idempotency_key == _key(account, plan.payload))).one_or_none()
        result.update(id=doc, version=1, sha256=plan.digest, prompt=plan.payload["input"]["prompt"],
                      scenario=plan.payload["scenario"], job_id=None)
        if not job:
            return result
        call = _call(conn, account, job.id)
        op = (call.provider_meta or {}).get("id") if call else None
        if op and not _accepted(conn, job, op):
            daily.fail("MUSE_OPERATION_CHANGED")
        counts = Counter(conn.scalars(select(AuditLog.action).where(AuditLog.entity_type == "muse_mock",
                         AuditLog.entity_id == job.id)))
        data = job.result or {}
        phase = data.get("phase", "QUEUED")
        if call and not op:
            phase = "SUBMITTING" if job.state == "RUNNING" and call.state == "SUBMITTING" else "OUTCOME_UNKNOWN"
        elif op and not data.get("review") and job.state in ("FAILED", "CANCELLED", "DEAD_LETTER"):
            phase = "CHECK_REQUIRED"
        if data.get("review"):
            source = conn.execute(select(Artifact.__table__).where(Artifact.account_id == account,
                                  Artifact.id == job.id)).mappings().one()
            ref = data["review"]
            _origin(conn, account, job, source, ref["run_id"])
            if data.get("master"):
                pin = data["master"]
                if not conn.scalar(select(Artifact.id).where(
                        Artifact.id == pin["id"], Artifact.account_id == account, Artifact.sha256 == pin["sha256"],
                        Artifact.content_item_id == ref["item_id"], Artifact.pipeline_run_id == ref["run_id"],
                        Artifact.state == "COMPLETE")):
                    daily.fail("MUSE_MASTER_CHANGED")
        recheck_info = None
        if (op and job.state == "FAILED" and job.last_error == "PermanentJobError: MUSE_POLL_TIMEOUT"
                and data.get("phase") == "POLLING"):
            recheck_info = _recheck_window(job, call, plan.payload["input"])
        return {**result, "job_id": job.id, "state": job.state, "phase": phase, "operation_id": op,
                "recheck": recheck_info,
                "poll_wait": _poll_wait(job) if op and phase == "POLLING" else None,
                "counts": {k: counts[k] for k in ("create", "status", "content")},
                "source_sha256": data.get("source_sha256"), "review": data.get("review"),
                "master": data.get("master") if job.state == "COMPLETED" else None}


def _bound(conn, ctx):
    daily._fenced(conn, ctx.lease)
    p = ctx.payload
    account = daily._account(conn, p["slug"])
    plan = _plan(conn, account, p["doc"])
    job = conn.execute(select(jobs).where(jobs.c.id == ctx.lease.job_id)).one()
    if (job.payload != p or job.stage != STAGE or job.account_id != account or account != p["account"]
            or p["digest"] != plan.digest or p["scenario"] != plan.payload["scenario"]
            or job.idempotency_key != _key(account, plan.payload)):
        daily.fail("MUSE_BINDING_CHANGED")
    return job, plan.payload["input"]


def _accepted(conn, job, operation):
    # The simulator owns the acceptance receipt independently of the client's operation ID.
    # An unacknowledged ID cannot be recovered by looking in this journal.
    receipt = conn.execute(select(AuditLog.detail).where(
        AuditLog.entity_type == "muse_mock", AuditLog.entity_id == job.id,
        AuditLog.action == "create")).scalar_one_or_none()
    return receipt == {"binding": hash_payload([job.account_id, job.idempotency_key, operation])}


def _provider(ctx, tools, inputs) -> MediaGenerationProvider:
    def record(event, operation):
        with write_transaction(ctx.engine) as conn:
            job, _ = _bound(conn, ctx)
            detail = {"binding": hash_payload([job.account_id, job.idempotency_key, operation])}
            audit.record(conn, actor="worker:muse", action=event, entity_type="muse_mock",
                         entity_id=job.id, detail=detail)
            return event == "create" or _accepted(conn, job, operation)
    return muse.MuseVideo(muse.simulator(ctx, tools, inputs, record))


def _session():
    # The supervisor outlives individual CPU workers. Only used by the restart simulation.
    parent = psutil.Process().parent()
    return hash_payload([parent.pid, parent.create_time()])


def _dispatch(ctx, tools):
    with write_transaction(ctx.engine) as conn:
        job, inputs = _bound(conn, ctx)
        call = _call(conn, job.account_id, job.id)
        if call:
            meta = call.provider_meta or {}
            if (not meta.get("id") or not _accepted(conn, job, meta["id"])
                    or not _matches(call, job, inputs)):
                daily.fail("MUSE_OUTCOME_UNKNOWN")
            return meta
        if job.result:
            daily.fail("MUSE_LEDGER_CHANGED")
        now, cid = utcnow(), new_ulid()
        conn.execute(calls.insert().values(id=cid, provider=muse.PROVIDER, model=muse.MODEL, role=ROLE,
            account_id=job.account_id, job_id=job.id, subject_key=job.idempotency_key, request_id=cid,
            owner_scope="GLOBAL", global_reason="Offline Studio rehearsal", request_sha256=hash_payload(inputs),
            prompt_sha256=sha256_hex(inputs["prompt"].encode()), state="SUBMITTING", success=False,
            created_at=now, submitted_at=now, estimated_cost_currency="USD", estimated_cost_micros=0,
            actual_cost_currency="USD", actual_cost_micros=0))
    # Crash here, or an ambiguous response: neither reclaim nor Retry may create again.
    ctx.check_cancelled()
    provider = _provider(ctx, tools, inputs)
    try:
        operation = provider.create(inputs, "")
    except ResultError:
        with write_transaction(ctx.engine) as conn:
            conn.execute(calls.update().where(calls.c.id == cid).values(state="OUTCOME_UNKNOWN",
                         finished_at=utcnow(), error_class="TRANSPORT"))
        daily.fail("MUSE_OUTCOME_UNKNOWN")
    meta = {"id": operation, "session": _session()}
    with write_transaction(ctx.engine) as conn:
        if conn.scalar(select(calls.c.id).where(calls.c.role == ROLE, calls.c.provider_meta["id"].as_string() == operation)):
            daily.fail("MUSE_OPERATION_CONFLICT")
        conn.execute(calls.update().where(calls.c.id == cid).values(provider_meta=meta))
    return meta


def _origin(conn, account, job, source, run_id):
    p, state = job.payload, job.result
    plan = _plan(conn, account, p["doc"])
    call = _call(conn, account, job.id)
    run = conn.execute(select(PipelineRun.client_request_id, PipelineRun.config_snapshot).where(
        PipelineRun.account_id == account, PipelineRun.id == run_id)).one()
    expected = {"method": "MUSE_MOCK", "job_id": job.id, "recipe_sha256": plan.digest}
    if (job.stage != STAGE or job.account_id != account or p["account"] != account or p["digest"] != plan.digest
            or source["account_id"] != account or not call or not (call.provider_meta or {}).get("id")
            or job.idempotency_key != _key(account, plan.payload) or call.state != "SUCCESS"
            or call.subject_key != job.idempotency_key or call.request_sha256 != hash_payload(plan.payload["input"])
            or call.provider != muse.PROVIDER or call.model != muse.MODEL or not call.success
            or call.output_sha256 != source["sha256"] or source["id"] != job.id or source["state"] != "COMPLETE"
            or source["rights_version"] != 1 or source["rights_class"] != "OWN"
            or source["producer"] != {"method": "MUSE_MOCK", "operation_id": call.provider_meta["id"], "job_id": job.id}
            or not _accepted(conn, job, call.provider_meta["id"])
            or not state or state["source_sha256"] != source["sha256"] or state["review"]["run_id"] != run_id
            or run.client_request_id != f"whole-{job.id}" or run.config_snapshot.get("whole") != expected):
        daily.fail("MUSE_SOURCE_CHANGED")
    return expected


def check_origin(conn, account, payload, source, run_id):
    job = conn.execute(select(jobs).where(jobs.c.id == payload["origin"]["job_id"], jobs.c.stage == STAGE,
                       jobs.c.account_id == account)).one_or_none()
    if not job or payload["origin"] != _origin(conn, account, job, source, run_id):
        daily.fail("MUSE_SOURCE_CHANGED")


def _attach(ctx, tools, paths, inputs, op):
    provider = _provider(ctx, tools, inputs)
    target = ctx.attempt_dir / "received.mp4"
    receipt = provider.receive(op, inputs, sha256_hex(inputs["prompt"].encode()), target, tools.ffprobe)
    ctx.check_cancelled()
    account, job_id = ctx.payload["account"], ctx.lease.job_id
    rel, media = whole_review._stage(paths, ctx.settings, account, job_id, None, target.read_bytes(), receipt)
    with write_transaction(ctx.engine) as conn:
        job, current = _bound(conn, ctx)
        call = _call(conn, account, job_id)
        if (job.result or {}).get("review") or current != inputs or not call or call.provider_meta["id"] != op:
            daily.fail("MUSE_SOURCE_CHANGED")
        now, digest = utcnow(), receipt["sha256"]
        conn.execute(Artifact.__table__.insert().values(
            id=job_id, account_id=account, artifact_class="SOURCE_LOCAL", state="COMPLETE",
            producer_key=f"muse:{job_id}", producer={"method": "MUSE_MOCK", "job_id": job_id, "operation_id": op},
            rel_path=rel, sha256=digest, size_bytes=receipt["size_bytes"], time_domain="SOURCE",
            original_name="muse-mock.mp4", media_info=media, retention_class="KEEP_WITH_RUN",
            rights_class="OWN", rights_version=1, rights_basis="Self-generated test signal for offline Review",
            rights_evidence_note=f"Local simulation {op}", rights_attested_by="ui", rights_attested_at=now))
        audit.record(conn, actor="ui", action="rights.attested", entity_type="artifact", entity_id=job_id,
                     detail={"class": "OWN", "version": 1})
        payload = editdoc.validate_whole({
            "schema": editdoc.SCHEMA, "kind": editdoc.WHOLE_KIND, "audio_intent": "AUDIBLE",
            "origin": {"method": "MUSE_MOCK", "job_id": job_id, "recipe_sha256": ctx.payload["digest"]},
            "source": {"artifact_id": job_id, "sha256": digest},
            "range": {"start_us": 0, "end_us": editdoc.WHOLE_DURATION_US, "time_derivation_algo": editdoc.WHOLE_ALGO},
            "framing": {"policy": "FIT_BLUR"}, "captions": {"enabled": False}})
        ref = whole_review.create_whole(conn, account, job_id, "MOCK · "+inputs["prompt"][:110], payload, "OWN", 1)
        state = {"phase": "MASTER", "review": ref, "source_sha256": digest}
        conn.execute(calls.update().where(calls.c.id == call.id).values(state="SUCCESS", success=True,
                     output_sha256=digest, finished_at=now, error_class=None))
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
                job, _ = _bound(conn, ctx)
                call = _call(conn, job.account_id, job.id)
                if not call or call.provider_meta["id"] != operation:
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
        call = _call(conn, job.account_id, job.id)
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


@register(STAGE)
def worker(ctx):
    try:
        tools = _tools(ctx.settings)
        paths = MediaPaths(ctx.settings.media_dir)
        with ctx.engine.connect() as conn:
            job, inputs = _bound(conn, ctx)
        state = job.result or {}
        if state.get("phase") == "READY":
            return state
        if "recheck_id" in state:
            ctx.report_progress(deadline_in_s=180)
            state = _recheck_once(ctx, tools, paths)
        elif not state.get("review"):
            ctx.report_progress(deadline_in_s=180)
            meta = _dispatch(ctx, tools)
            if ctx.payload["scenario"] == "restart" and meta["session"] == _session():
                with write_transaction(ctx.engine) as conn:
                    _bound(conn, ctx)
                    conn.execute(jobs.update().where(jobs.c.id == job.id).values(result={"phase": "WAIT_RESTART"}))
                raise ResourceUnavailable("MUSE_WAIT_RESTART", retry_after_s=5)
            state = _poll(ctx, tools, paths, inputs, meta["id"], state)
        ctx.check_cancelled()
        ref = state["review"]
        answer = review.request_render(ctx.engine, paths, job.account_id, ref["item_id"],
            edit_version_id=ref["edit_version_id"], tools=tools, actor="policy:muse-mock",
            fence=lambda conn: _bound(conn, ctx))["approval_render"]
        if answer["state"] in ("FAILED", "CANCELLED", "DEAD_LETTER", "UNAVAILABLE"):
            daily.fail("MUSE_MASTER_FAILED")
        if answer["state"] != "READY":
            raise ResourceUnavailable("MUSE_WAIT_MASTER", retry_after_s=3)
        with write_transaction(ctx.engine) as conn:
            _bound(conn, ctx)
            digest = conn.execute(select(Artifact.sha256).where(Artifact.account_id == job.account_id,
                Artifact.pipeline_run_id == ref["run_id"], Artifact.id == answer["artifact_id"],
                Artifact.state == "COMPLETE")).scalar_one()
            result = dict(state, phase="READY", master={"id": answer["artifact_id"], "sha256": digest})
            conn.execute(jobs.update().where(jobs.c.id == job.id).values(result=result))
        return result
    except ResultError as exc:
        if str(exc) == "MUSE_READ_FAILED":
            raise TransientJobError(str(exc)) from None
        raise PermanentJobError(str(exc)) from None
    except review.ReviewError as exc:
        raise PermanentJobError(exc.code) from None
