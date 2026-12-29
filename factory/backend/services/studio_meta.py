"""Single paid Muse extension of a verified Studio rehearsal. No authority in a workflow or URL."""
from __future__ import annotations

import json
import os
import re
from datetime import timedelta
from hmac import compare_digest
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.ai import budget, providers
from factory.backend.api.routes import creative
from factory.backend.core.ids import hash_payload, sha256_hex, utcnow
from factory.backend.core.money import Money
from factory.backend.creative import muse
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, AuditLog, Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import audit, social_daily as daily
from factory.backend.services.integrations_service import BUDGET_TIME_ZONE

STAGE = "creative.studio.muse"
ROLE = "STUDIO_META_VIDEO"
PERMIT = "studio-meta-permit.json"
SCHEMA = "studio.meta-video/1"
EVENTS = "studio_meta"
_HEX = r"^[0-9a-f]{64}$"


class Permit(BaseModel):
    """Provisioned by the operator outside the application. No credential in this file."""
    model_config = ConfigDict(extra="forbid")
    account_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    request_sha256: str = Field(pattern=_HEX)
    project: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    credential_sha256: str = Field(pattern=_HEX)
    rights_reference: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,96}$")
    rights: Literal["LICENSED"]
    eligibility: Literal["OPERATOR_AND_END_USERS_ELIGIBLE"]
    approval: Literal["ONE_PERSONAL_TEXT_VIDEO"]
    currency: Literal["USD"]
    max_micros: int = Field(strict=True, ge=1_200_000, le=1_200_000)
    expires_at: AwareDatetime


def _credential(permit):
    # No inherited environment fallback or key shared across accounts.
    import keyring

    instance = f"meta-muse-{permit.account_id}-{permit.project}"
    try:
        token = keyring.get_password(providers.KEYRING_SERVICE, providers.keyring_username(instance))
    except Exception:
        return None
    if not token or not re.fullmatch(r"[!-~]{1,4096}", token):
        return None
    return token if compare_digest(sha256_hex(token), permit.credential_sha256) else None


def _permit(settings, account, digest):
    if (not settings or not settings.meta_video_session or settings.net_workers != 1
            or settings.desktop_discovery_only or settings.desktop_replicate_only
            or settings.media_generation_enabled):
        daily.fail("META_SESSION_REQUIRED", 403)
    path = settings.data_dir / PERMIT
    try:
        if path.is_symlink() or not path.is_file() or path.resolve() != settings.data_dir.resolve() / PERMIT:
            raise ValueError
        with path.open("rb") as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            raise ValueError
        grant = Permit.model_validate(json.loads(raw, object_pairs_hook=muse._unique_fields))
    except (OSError, ValueError, RecursionError, OverflowError, RuntimeError, muse.ResultError):
        daily.fail("META_OWNER_PERMIT_REQUIRED", 403)
    now = utcnow()
    if (grant.account_id != account or grant.request_sha256 != digest
            or not now < grant.expires_at <= now + timedelta(hours=24)):
        daily.fail("META_OWNER_PERMIT_REQUIRED", 403)
    return grant


def _authorize(conn, settings, account, ref, *, reserve):
    if kill_switch_engaged(conn):
        daily.fail("MUSE_START_BLOCKED")
    grant = _permit(settings, account, ref["request_sha256"])
    if "grant_sha256" in ref and hash_payload(grant.model_dump(mode="json")) != ref["grant_sha256"]:
        daily.fail("META_GRANT_CHANGED", 403)
    if reserve:
        try:
            budget.check_reservation(conn, budget.get_policy(conn, BUDGET_TIME_ZONE), muse.META_ESTIMATE, utcnow())
        except budget.BudgetError as exc:
            daily.fail(exc.code, 403)
    return grant


def _reference(account, plan, parent):
    data = {"account_id": account, "doc": plan.document_id, "digest": plan.digest,
            "project_run": parent.result["review"]["run_id"], "master": parent.result["master"],
            "provider": muse.META_PROVIDER, "input": plan.payload["input"], "estimate": muse.META_ESTIMATE.public()}
    return {"project_run": data["project_run"], "request_sha256": hash_payload(data)}


def offer(conn, settings, account, plan, parent):
    ref = _reference(account, plan, parent)
    enabled = False
    try:
        grant = _authorize(conn, settings, account, ref, reserve=True)
        enabled = bool(_credential(grant)) and not conn.scalar(select(Job.id).where(
            Job.account_id == account, Job.stage == STAGE, Job.idempotency_key == ref["request_sha256"]))
    except ReviewError:
        pass
    return {"model": muse.MODEL, "duration": 15, "ratio": "9:16", "resolution": "720p",
            "estimate_micros": muse.META_ESTIMATE.amount_micros, "currency": "USD",
            "enabled": enabled, "request_sha256": ref["request_sha256"]}


def _commission(conn, account, doc):
    from factory.backend.services import studio_muse as studio

    # Only an existing normal Studio project can own the request. Never fabricate a global charge.
    source = conn.execute(select(studio.versions).where(
        studio.versions.c.account_id == account, studio.versions.c.kind == studio.KIND,
        studio.versions.c.document_id == doc, studio.versions.c.version == 1)).one_or_none()
    if not source or source.payload.get("provider") != muse.PROVIDER:
        daily.fail("MUSE_WORKFLOW_MISSING", 404)
    plan = studio._plan(conn, account, doc)
    parent = conn.execute(select(Job.__table__).where(
        Job.account_id == account, Job.stage == studio.STAGE,
        Job.idempotency_key == studio._key(account, plan.payload))).one_or_none()
    if (plan.payload["scenario"] != "normal" or not parent or parent.state != "COMPLETED"
            or (parent.result or {}).get("phase") != "READY"):
        daily.fail("META_REHEARSAL_REQUIRED")
    studio._check_result(conn, account, parent, parent.result)
    return plan, _reference(account, plan, parent)


def spec(account, plan, ref, grant_sha256):
    return {"schema": SCHEMA, "account_id": account, "provider": muse.META_PROVIDER,
            "input": plan.payload["input"], "scenario": "normal", "commission": plan.document_id,
            "grant_sha256": grant_sha256, **ref}


def validate(conn, account, data):
    if not re.fullmatch(_HEX, data["grant_sha256"]):
        daily.fail("META_GRANT_CHANGED")
    plan, ref = _commission(conn, account, data["commission"])
    return spec(account, plan, ref, data["grant_sha256"])


def start(engine, settings, slug, doc, sha, request_sha):
    from factory.backend.services import studio_muse as studio

    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        plan, ref = _commission(conn, account, doc)
        if sha != plan.digest or request_sha != ref["request_sha256"]:
            daily.fail("MUSE_BINDING_CHANGED")
        key = request_sha[:36]
        previous = conn.execute(select(Job.__table__).where(
            Job.account_id == account, Job.stage == STAGE, Job.idempotency_key == request_sha)).one_or_none()
        if previous:
            if previous.payload != studio._payload(account, slug, studio._plan(conn, account, key)):
                daily.fail("MUSE_BINDING_CHANGED")
            return {"account_id": account, "job_id": previous.id, "id": key}
        grant = _authorize(conn, settings, account, ref, reserve=True)
        if not _credential(grant):
            daily.fail("META_CREDENTIAL_REQUIRED", 403)
        data = spec(account, plan, ref, hash_payload(grant.model_dump(mode="json")))
        with Session(conn) as session:
            creative.append(session, account, studio.KIND, key, 0, data)
        payload = studio._payload(account, slug, studio._plan(conn, account, key))
        job = enqueue_in(conn, JobSpec(STAGE, ResourceClass.NET, payload, account_id=account,
                                     idempotency_key=request_sha, max_attempts=4))
        audit.record(conn, actor="ui", action="meta.authorized", entity_type=EVENTS, entity_id=job.job_id,
                     detail={"request_sha256": request_sha, "grant_sha256": data["grant_sha256"],
                             "rights_reference": grant.rights_reference, "owner_run": ref["project_run"]})
        return {"account_id": account, "job_id": job.job_id, "id": key}


def reservation(conn, settings, job):
    grant = _authorize(conn, settings, job.account_id, job.payload, reserve=True)
    if not _credential(grant):
        daily.fail("META_CREDENTIAL_REQUIRED", 403)
    return dict(owner_scope="PIPELINE_RUN", pipeline_run_id=job.payload["project_run"],
                estimated_cost_currency="USD", estimated_cost_micros=muse.META_ESTIMATE.amount_micros,
                actual_cost_micros=None, actual_cost_currency=None)


def billing_matches(call, job):
    return (call.role == ROLE and call.account_id == job.account_id and call.job_id == job.id
            and call.owner_scope == "PIPELINE_RUN" and call.pipeline_run_id == job.payload["project_run"]
            and call.request_id == call.id and call.estimated_cost_currency == "USD"
            and call.estimated_cost_micros == muse.META_ESTIMATE.amount_micros
            and call.actual_cost_micros is None and call.actual_cost_currency is None)


def _event(conn, job, name):
    return conn.execute(select(AuditLog.detail).where(
        AuditLog.entity_type == EVENTS, AuditLog.entity_id == job.id, AuditLog.action == name)).scalar_one_or_none()


def rights_reference(conn, job):
    ref = _event(conn, job, "meta.authorized")
    if (not ref or ref.get("grant_sha256") != job.payload["grant_sha256"]
            or ref.get("request_sha256") != job.idempotency_key or ref.get("owner_run") != job.payload["project_run"]
            or not ref.get("rights_reference")):
        daily.fail("META_GRANT_CHANGED")
    return ref["rights_reference"]


def _binding(job, operation):
    return {"binding": hash_payload([job.account_id, job.idempotency_key, job.payload["grant_sha256"], operation])}


def accepted(conn, job, operation):
    return (_event(conn, job, "create") == _binding(job, None)
            and _event(conn, job, "accepted") == _binding(job, operation))


def _acknowledge(conn, job, operation):
    if _event(conn, job, "create") != _binding(job, None) or _event(conn, job, "accepted"):
        daily.fail("MUSE_OPERATION_CHANGED")
    if conn.scalar(select(AICall.id).where(AICall.provider == muse.META_PROVIDER,
                   AICall.provider_meta["id"].as_string() == operation)):
        return False
    audit.record(conn, actor="worker:meta", action="accepted", entity_type=EVENTS,
                 entity_id=job.id, detail=_binding(job, operation))
    return True


def finish_create(ctx, inputs, cid, operation):
    """Keep the original call's acknowledgement even after cancellation. No job write or GET here."""
    from factory.backend.services import studio_muse as studio

    with write_transaction(ctx.engine) as conn:
        job = conn.execute(select(Job.__table__).where(Job.id == ctx.lease.job_id)).one()
        call = studio._call(conn, job.account_id, job.id)
        # A new worker may have settled this call while the original POST
        # was still in flight. Its late ID can only augment that same receipt.
        interrupted = (call is not None and call.state == "OUTCOME_UNKNOWN"
                       and call.error_class == "INTERRUPTED" and call.finished_at is not None)
        if (job.stage != STAGE or job.payload != ctx.payload or job.idempotency_key != ctx.payload["request_sha256"]
                or job.account_id != ctx.payload["account"] or not call or call.id != cid
                or not studio._matches(call, job, inputs) or call.provider_meta is not None
                or call.prompt_sha256 != sha256_hex(inputs["prompt"])
                or (call.state != "SUBMITTING" and not interrupted) or call.success or call.output_sha256 is not None):
            daily.fail("MUSE_OPERATION_CHANGED")
        rights_reference(conn, job)
        now = utcnow()
        active = (not interrupted and job.state == "RUNNING" and job.lease_token == ctx.lease.token
                  and job.lease_expires_at > now
                  and not kill_switch_engaged(conn))
        if operation is None:
            error = "INTERRUPTED" if interrupted else "TRANSPORT"
        elif not _acknowledge(conn, job, operation):
            error = "BAD_RESPONSE"
        else:
            error = None if active else "INTERRUPTED"
        values = {}
        if error:
            values.update(state="OUTCOME_UNKNOWN", error_class=error, finished_at=call.finished_at or now)
        if operation and error != "BAD_RESPONSE":
            values["provider_meta"] = {"id": operation}
        conn.execute(AICall.__table__.update().where(AICall.id == cid).values(**values))
    if error:
        daily.fail("MUSE_OUTCOME_UNKNOWN")
    return {"id": operation}


def _claim_root():
    # Local anti-replay journal must survive restoring or cloning the application's data folder.
    return Path.home() / ".kadrdeck" / "meta-submissions"


def _claim_once(conn, job, call):
    now = utcnow()
    policy = budget.get_policy(conn, BUDGET_TIME_ZONE)
    if budget.window_starts(policy.time_zone, call.created_at) != budget.window_starts(policy.time_zone, now):
        daily.fail("META_BUDGET_WINDOW_CHANGED")
    try:
        # The submitting call already counts. Reject reduced caps without counting this call twice.
        budget.check_reservation(conn, policy, Money(0, "USD"), now)
    except budget.BudgetError as exc:
        daily.fail(exc.code, 403)
    if not re.fullmatch(_HEX, job.idempotency_key):
        daily.fail("MUSE_BINDING_CHANGED")
    try:
        root = _claim_root()
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        if root.resolve() != root.absolute():
            raise OSError
        # An interrupted mark consumes the grant too. No token, prompt or profile in the file.
        with (root / job.idempotency_key).open("xb") as mark:
            mark.write(b"1")
            mark.flush()
            os.fsync(mark.fileno())
    except (OSError, RuntimeError):
        daily.fail("META_CLAIM_UNAVAILABLE")


def provider(ctx, inputs):
    from factory.backend.services import studio_muse as studio

    p = ctx.payload
    permit = _permit(ctx.settings, p["account"], p["request_sha256"])
    token = _credential(permit)
    if not token:
        daily.fail("META_CREDENTIAL_REQUIRED", 403)

    def guard(event, operation):
        ctx.check_cancelled()
        with write_transaction(ctx.engine) as conn:
            job, current = studio._bound(conn, ctx)
            call = studio._call(conn, job.account_id, job.id)
            grant = _authorize(conn, ctx.settings, job.account_id, p, reserve=False)
            if (not call or not studio._matches(call, job, inputs) or current != inputs
                    or permit != grant or not compare_digest(_credential(grant) or "", token)
                    or rights_reference(conn, job) != grant.rights_reference
                    or call.state != "SUBMITTING" or call.success or call.output_sha256 is not None):
                daily.fail("META_GRANT_CHANGED")
            if event == "create":
                if operation is not None or call.provider_meta is not None or _event(conn, job, "create"):
                    daily.fail("MUSE_OUTCOME_UNKNOWN")
                _claim_once(conn, job, call)
            elif (event not in ("status", "content") or not operation
                  or (call.provider_meta or {}).get("id") != operation or not accepted(conn, job, operation)):
                daily.fail("MUSE_OPERATION_CHANGED")
            audit.record(conn, actor="worker:meta", action=event, entity_type=EVENTS,
                         entity_id=job.id, detail=_binding(job, operation))

    return muse.MetaVideo(token, before_request=guard)
