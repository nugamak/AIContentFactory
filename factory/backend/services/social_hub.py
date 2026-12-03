"""Account-scoped, offline publishing plans; the existing PUB queue owns scheduling and recovery."""
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select

from factory.backend.core.ids import hash_payload, new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import (
    Account, Artifact, ContentItem, EditDocumentVersion, Job, PipelineRun, PlatformConnection,
    Publication, PublicationAttempt, QuotaLedgerEntry, ReviewDecision,
)
from factory.backend.jobs import social_journal as journal
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import X_UPLOAD_STAGE, JobQueue, JobSpec, LeaseLost, cancel_in, enqueue_in
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ErrorClass, JobState as S, ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError, check_publication_master, confirm_publication_master
from factory.backend.services import social_providers as providers
from factory.backend.services.social_tables import events, links, requests, reservations
from factory.backend.services.youtube_upload_chunks import verified_master
from factory.backend.workers.handlers import register

MOCK_DAILY_LIMIT = 10
PUBLIC_ERRORS = frozenset({
    "APPROVAL_MISMATCH", "APPROVAL_REQUIRED", "MOCK_OUTCOME_UNKNOWN", "MOCK_PROVIDER_REFUSED",
    "READINESS_CHANGED", "RENDER_MISMATCH", "RENDER_UNAVAILABLE", "RIGHTS_ATTESTATION_INCOMPLETE",
    "RIGHTS_UNKNOWN", "SOCIAL_ACCOUNT_INACTIVE", "SOCIAL_APPROVAL_OR_RIGHTS_CHANGED",
    "SOCIAL_DESTINATION_CHANGED", "SOCIAL_FACTORY_STOPPED", "SOCIAL_GRANT_CHANGED",
    "SOCIAL_MANIFEST_CHANGED", "SOCIAL_MOCK_QUOTA_EXHAUSTED", "SOCIAL_PILOT_MEDIA_LIMIT",
    "SOURCE_MISMATCH", "VERSION_SUPERSEDED",
})


def _quota(conn, account, now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    platform = Job.payload["platform"].as_string()
    rows = conn.execute(select(platform, func.count()).select_from(events).join(Job, Job.id == events.c.job_id)
                        .where(Job.account_id == account, Job.stage == journal.STAGE, events.c.kind == "SUBMITTING",
                               events.c.at >= start, events.c.at < end).group_by(platform))
    counts = dict(rows.all())
    return {code: {"limit": MOCK_DAILY_LIMIT, "used": counts.get(code, 0),
                   "remaining": max(0, MOCK_DAILY_LIMIT - counts.get(code, 0)),
                   "resets_at": end.isoformat(), "live_remaining": None} for code in providers.CATALOG}

def refuse(code, status=409):
    raise ReviewError(code, code, status)


def _link(conn, account, key):
    row = conn.execute(select(links).where(links.c.account_id == account, links.c.id == key)).mappings().one_or_none()
    if row is None:
        refuse("SOCIAL_CONNECTION_NOT_FOUND", 404)
    return row


def _job(conn, account, key):
    row = conn.execute(select(Job.__table__).where(Job.id == key, Job.account_id == account,
                       Job.stage == journal.STAGE)).mappings().one_or_none()
    if row is None:
        refuse("SOCIAL_JOB_NOT_FOUND", 404)
    return row


def link(engine, account, body):
    platform, ext, label = body["platform"], body["external_id"], body["label"]
    scopes = sorted(set(body["scopes"]))
    if (platform not in providers.CATALOG or not providers.validate_external_id(platform, ext)
            or not label.strip() or len(label) > 100
            or not set(scopes).issubset(providers.CATALOG[platform]["required_scopes"])):
        refuse("SOCIAL_INVALID_MOCK_LINK", 422)
    with write_transaction(engine) as conn:
        key = conn.scalar(select(links.c.id).where(links.c.account_id == account,
                          links.c.platform == platform, links.c.external_id == ext))
        grant = dict(label=label, scopes=scopes, auth_state="MOCK_GRANTED")
        expected = body.get("expected_version")
        if key is None:
            if expected is not None:
                refuse("SOCIAL_STALE_LINK")
            key = new_ulid()
            conn.execute(links.insert().values(id=key, account_id=account, platform=platform,
                                               external_id=ext, version=1, **grant))
        else:
            old = _link(conn, account, key)
            if any(old[k] != v for k, v in grant.items()):
                if expected != old["version"]:
                    refuse("SOCIAL_STALE_LINK")
                conn.execute(links.update().where(links.c.id == key).values(version=old["version"]+1, **grant))
        return dict(_link(conn, account, key))


def revoke(engine, account, connection_id, expected_version):
    with write_transaction(engine) as conn:
        old = _link(conn, account, connection_id)
        if old["auth_state"] != "MOCK_REVOKED":
            if expected_version != old["version"]:
                refuse("SOCIAL_STALE_LINK")
            conn.execute(links.update().where(links.c.id == connection_id).values(
                auth_state="MOCK_REVOKED", scopes=[], version=old["version"]+1))
        return dict(_link(conn, account, connection_id))


def scheduled_utc(local, timezone):
    try:
        wall = datetime.strptime(local, "%Y-%m-%dT%H:%M")
        zone = ZoneInfo(timezone)
        choices = {wall.replace(tzinfo=zone, fold=f).astimezone(UTC) for f in (0, 1)}
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        refuse("SOCIAL_INVALID_TIME", 422)
    valid = [d for d in choices if d.astimezone(zone).replace(tzinfo=None) == wall]
    if len(valid) != 1:
        refuse("SOCIAL_DST_TIME_AMBIGUOUS_OR_MISSING", 422)
    return valid[0]


def _active(conn, account):
    if conn.scalar(select(Account.status).where(Account.id == account)) != "ACTIVE":
        refuse("SOCIAL_ACCOUNT_INACTIVE")


def _grant(conn, account, key, version):
    row = _link(conn, account, key)
    required = providers.CATALOG[row["platform"]]["required_scopes"]
    if row["version"] != version or row["auth_state"] != "MOCK_GRANTED" or not set(required).issubset(row["scopes"]):
        refuse("SOCIAL_GRANT_CHANGED")
    return row


def _bound(engine, paths, account, chosen):
    checked = check_publication_master(engine, paths, account, chosen["item_id"], chosen["edit_id"], chosen["artifact_id"])
    if any(chosen[k] != checked.binding[k] for k in ("decision_id", "rights_version", "sha256")):
        refuse("SOCIAL_APPROVAL_OR_RIGHTS_CHANGED")
    if not 0 < checked.size_bytes <= 16 * 1024**2 or not checked.rel_path.lower().endswith(".mp4"):
        refuse("SOCIAL_PILOT_MEDIA_LIMIT", 422)
    return checked


def _replay(conn, account, key, digest):
    row = conn.execute(select(requests.c.digest, requests.c.job_ids).where(
        requests.c.account_id == account, requests.c.request_id == key)).one_or_none()
    if row and row.digest != digest:
        refuse("SOCIAL_REQUEST_CONFLICT")
    return {"jobs": row.job_ids} if row else None


def schedule(engine, paths, account, body, timezone):
    key = str(UUID(str(body["request_id"])))
    digest = hash_payload(body)
    with engine.connect() as conn:
        prior = _replay(conn, account, key, digest)
    if prior:
        return prior
    chosen, targets = body["master"], body["targets"]
    if not 1 <= len(targets) <= 12 or len({t["connection_id"] for t in targets}) != len(targets):
        refuse("SOCIAL_INVALID_TARGETS", 422)
    if body["timezone"] != timezone:
        refuse("SOCIAL_ACCOUNT_TIMEZONE_CHANGED")
    instant = scheduled_utc(body["local_time"], timezone)
    if instant < utcnow().replace(second=0, microsecond=0):
        refuse("SOCIAL_SCHEDULE_IN_PAST", 422)
    checked = _bound(engine, paths, account, chosen)
    with write_transaction(engine) as conn:
        prior = _replay(conn, account, key, digest)
        if prior:
            return prior
        _active(conn, account)
        binding = confirm_publication_master(conn, account, checked)
        run_id = conn.scalar(select(ContentItem.pipeline_run_id).where(ContentItem.id == chosen["item_id"],
                                                                      ContentItem.account_id == account))
        ids = []
        for target in targets:
            dest = _grant(conn, account, target["connection_id"], target["version"])
            if not providers.validate_text(dest["platform"], target["text"]):
                refuse("SOCIAL_INVALID_TEXT", 422)
            scope = (reservations.c.account_id == account, reservations.c.connection_id == dest["id"],
                     reservations.c.item_id == chosen["item_id"])
            previous = conn.scalar(select(reservations.c.job_id).where(*scope))
            if previous and _job(conn, account, previous)["state"] not in (S.CANCELLED, S.FAILED):
                refuse("SOCIAL_DESTINATION_ALREADY_RESERVED")
            package = {**chosen, "source_artifact_id":binding["source_artifact_id"], "rights_class":binding["rights_class"],
                       "mode":"MOCK", "account_id":account, "run_id":run_id, "connection_id":dest["id"],
                       "external_id":dest["external_id"], "platform":dest["platform"], "version":dest["version"],
                       "text":target["text"], "scheduled_at":instant.isoformat(), "timezone":timezone,
                       "size_bytes":checked.size_bytes, "cost_usd":"0", "request_id":key}
            package["manifest_sha256"] = hash_payload(package)
            job = enqueue_in(conn, JobSpec(journal.STAGE, ResourceClass.PUB, package, not_before=instant,
                             account_id=account, pipeline_id=run_id, max_attempts=3))
            if previous:
                conn.execute(reservations.update().where(*scope).values(job_id=job.job_id))
            else:
                conn.execute(reservations.insert().values(account_id=account, connection_id=dest["id"],
                                                          item_id=chosen["item_id"], job_id=job.job_id))
            journal.append(conn, job.job_id, "SCHEDULED")
            ids.append(job.job_id)
        conn.execute(requests.insert().values(account_id=account, request_id=key, digest=digest, job_ids=ids))
        return {"jobs":ids}


def _fence(conn, lease):
    row = conn.execute(select(Job.state, Job.lease_token, Job.lease_expires_at).where(Job.id == lease.job_id)).one()
    if row.state != S.RUNNING or row.lease_token != lease.token or row.lease_expires_at <= utcnow():
        raise LeaseLost("The mock publication lease has ended.")


def _submit(engine, paths, lease, adapter):
    p, job_id = lease.payload, lease.job_id
    account, claim = p["account_id"], new_ulid()
    checked = _bound(engine, paths, account, p)
    with verified_master(paths, account, checked.rel_path, checked.size_bytes, checked.binding["sha256"]) as media:
        with write_transaction(engine) as conn:
            _fence(conn, lease)
            row = _job(conn, account, job_id)
            if row["payload"] != p or p["mode"] != "MOCK" or hash_payload({k:v for k,v in p.items() if k!="manifest_sha256"}) != p["manifest_sha256"]:
                refuse("SOCIAL_MANIFEST_CHANGED")
            if kill_switch_engaged(conn):
                refuse("SOCIAL_FACTORY_STOPPED")
            _active(conn, account)
            dest = _grant(conn, account, p["connection_id"], p["version"])
            if (dest["platform"], dest["external_id"]) != (p["platform"], p["external_id"]):
                refuse("SOCIAL_DESTINATION_CHANGED")
            confirm_publication_master(conn, account, checked)
            if "SUBMITTING" in journal.history(conn, job_id):
                refuse("SOCIAL_SUBMISSION_ALREADY_ATTEMPTED")
            if _quota(conn, account, utcnow())[dest["platform"]]["remaining"] == 0:
                refuse("SOCIAL_MOCK_QUOTA_EXHAUSTED")
            journal.append(conn, job_id, "SUBMITTING", claim=claim)
        try:
            receipt = adapter(p["platform"], package=p, media=media)
            valid = providers.validate_receipt(p["platform"], p, receipt)
            kind = "CONFIRMED" if valid else "UNKNOWN"
            data = {"post_id":receipt["post_id"]} if valid else {}
        except providers.ProviderError:
            kind, data = "REFUSED", {"code":"MOCK_PROVIDER_REFUSED"}
        except (providers.ProviderUnknown, OSError):
            kind, data = "UNKNOWN", {}
    with write_transaction(engine) as conn:
        row = _job(conn, account, job_id)
        seen = journal.history(conn, job_id)
        if seen.get("SUBMITTING", {}).get("claim") != claim or row["state"] not in (S.RUNNING, S.PUBLISH_STATUS_UNKNOWN):
            raise LeaseLost("The mock receipt does not belong to this attempt.")
        if kind not in seen:
            journal.append(conn, job_id, kind, **data)
        if row["state"] == S.PUBLISH_STATUS_UNKNOWN:
            journal.settle(conn, job_id, row["state"], utcnow())
    return {"mode":"MOCK"}


@register(journal.STAGE)
def mock_worker(ctx):
    ctx.check_cancelled()
    try:
        return _submit(ctx.engine, MediaPaths(ctx.settings.media_dir), ctx.lease, providers.simulate)
    except ReviewError as exc:
        raise PermanentJobError(exc.code) from None


def run_now(engine, paths, account, job_id, *, adapter=None):
    with engine.connect() as conn:
        _job(conn, account, job_id)
    queue = JobQueue(engine)
    lease = queue.lease(new_ulid(), ResourceClass.PUB, job_id=job_id)
    if lease:
        try:
            queue.start(lease)
            _submit(engine, paths, lease, adapter or providers.simulate)
            queue.complete(lease)
        except LeaseLost:
            pass
        except Exception as exc:
            try:
                queue.fail(lease, exc.code if isinstance(exc, ReviewError) else "SOCIAL_MOCK_FAILED",
                           error_class=ErrorClass.PERMANENT)
            except LeaseLost:
                pass
    with engine.connect() as conn:
        return _job_view(conn, _job(conn, account, job_id))


def cancel(engine, account, job_id):
    with write_transaction(engine) as conn:
        _job(conn, account, job_id)
        cancel_in(conn, job_id, social_account=account, reason="Mock schedule cancelled.")
        return _job_view(conn, _job(conn, account, job_id))


def _job_view(conn, row):
    p = row["payload"]
    timeline = conn.execute(select(events.c.kind, events.c.at).where(events.c.job_id == row["id"])
                            .order_by(events.c.id))
    info = {k:p[k] for k in ("mode","platform","item_id","external_id","connection_id","text","scheduled_at","cost_usd")}
    # The worker stores exception descriptions for diagnostics. Expose only stable public codes.
    error = None
    if row["last_error"] and row["state"] != S.CANCELLED:
        code = row["last_error"].removeprefix("PermanentJobError: ")
        error = code if code in PUBLIC_ERRORS else "SOCIAL_MOCK_FAILED"
    return {**info, "id":row["id"], "state":row["state"], "error":error,
            "post_id":(row["result"] or {}).get("post_id") if row["state"] == S.COMPLETED else None,
            "events":[{"kind":r.kind,"at":r.at.isoformat()} for r in timeline]}


def overview(engine, account, timezone):
    with engine.connect() as conn:
        destinations = conn.execute(select(links).where(links.c.account_id == account).order_by(links.c.id)).mappings()
        masters = conn.execute(select(ContentItem.id, ContentItem.label, EditDocumentVersion.id.label("edit_id"),
            EditDocumentVersion.payload, ReviewDecision.id.label("decision"), ReviewDecision.subject_artifact_id,
            ReviewDecision.subject_artifact_sha256, Artifact.rights_version)
            .join(ReviewDecision, ContentItem.current_review_decision_id == ReviewDecision.id)
            .join(EditDocumentVersion, ContentItem.current_edit_version_id == EditDocumentVersion.id)
            .join(PipelineRun, ContentItem.pipeline_run_id == PipelineRun.id)
            .join(Artifact, PipelineRun.source_artifact_id == Artifact.id)
            .where(ContentItem.account_id == account, ContentItem.review_state == "APPROVED",
                   ReviewDecision.edit_version_id == EditDocumentVersion.id, Artifact.account_id == account,
                   ReviewDecision.subject_artifact_id.is_not(None)).order_by(ContentItem.id.desc()))
        choices = [{"item_id":r.id,"edit_id":r.edit_id,"label":r.label,"artifact_id":r.subject_artifact_id,
                    "decision_id":r.decision,"sha256":r.subject_artifact_sha256,"rights_version":r.rights_version,
                    "duration_us":r.payload["range"]["end_us"]-r.payload["range"]["start_us"]} for r in masters]
        jobs = conn.execute(select(Job.__table__).where(Job.account_id == account, Job.stage == journal.STAGE)
                            .order_by(Job.created_at.desc(), Job.id.desc())).mappings()
        existing = [{"platform":"YOUTUBE","external_id":r.channel_id,"job_id":None,
                     "state":"CHANNEL_DECLARED","post_id":None,"mode":"OPERATOR","provenance":"DECLARED"} for r in conn.execute(
                         select(PlatformConnection.channel_id).where(PlatformConnection.account_id == account))]
        for r in conn.execute(select(PublicationAttempt.job_id, PublicationAttempt.state, PublicationAttempt.video_id,
                              PlatformConnection.channel_id, QuotaLedgerEntry.credential).select_from(PublicationAttempt)
                              .join(Publication, Publication.id == PublicationAttempt.publication_id)
                              .join(PlatformConnection, PlatformConnection.id == Publication.connection_id)
                              .join(QuotaLedgerEntry, QuotaLedgerEntry.id == PublicationAttempt.quota_id)
                              .where(Publication.account_id == account, PlatformConnection.account_id == account)):
            existing.append(dict(platform="YOUTUBE",external_id=r.channel_id,job_id=r.job_id,state=r.state,
                                 post_id=r.video_id if r.state=="UPLOAD_ACCEPTED" else None,
                                 mode="OPERATOR" if r.credential=="OAUTH" else "FIXTURE", provenance=r.credential))
        for r in conn.execute(select(Job.id, Job.payload, Job.state, Job.result)
                              .where(Job.account_id == account, Job.stage == X_UPLOAD_STAGE)):
            receipt = r.result or {}
            post = receipt.get("post_id")
            confirmed = (r.state == S.COMPLETED and receipt.get("phase") == "POST_CONFIRMED"
                         and isinstance(post, str) and re.fullmatch(r"[1-9][0-9]{0,18}", post))
            existing.append(dict(platform="X", external_id=r.payload["user_id"], job_id=r.id, state=r.state,
                                 post_id=post if confirmed else None, mode="OPERATOR", provenance="LOCAL_RECORD"))
        quotas = _quota(conn, account, utcnow())
        return {"mode":"MOCK","timezone":timezone,"providers":[{"platform":k,**v,"mock_quota":quotas[k]} for k,v in providers.CATALOG.items()],
                "connections":[dict(r) for r in destinations],"masters":choices,"existing":existing,
                "jobs":[_job_view(conn,r) for r in jobs]}
