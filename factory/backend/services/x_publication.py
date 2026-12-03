"""Operator-driven first X publication. The business job is also its durable transfer journal."""

import re
import time
from datetime import timedelta

from sqlalchemy import select, update

from factory.backend.core.ids import hash_payload, new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import ContentItem, Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import X_UPLOAD_STAGE, JobQueue, JobSpec, LeaseLost, cancel_in, enqueue_in
from factory.backend.jobs.states import LEASABLE, ErrorClass, JobState as S, ResourceClass, check_transition
from factory.backend.review.service import ReviewError, check_publication_master, confirm_publication_master
from factory.backend.services.x_wire import XWireError
from factory.backend.services.youtube_upload_chunks import verified_master

CHUNK_SIZE = 4 * 1024 * 1024
MAX_SIZE = 16 * 1024 * 1024
MAX_POLLS = 6
MAX_IDENTITIES = 3
_jobs = Job.__table__
_id = re.compile(r"[1-9][0-9]{0,18}")


def _row(conn, account, job_id):
    row = conn.execute(select(_jobs).where(_jobs.c.id == job_id, _jobs.c.account_id == account,
                                           _jobs.c.stage == X_UPLOAD_STAGE)).mappings().one_or_none()
    if row is None:
        raise ReviewError("X_JOB_NOT_FOUND", "X publication was not found for this account.", 404)
    return row


def _view(row):
    payload = row["payload"]
    progress = row["result"] or {}
    return {**payload, "job_id": row["id"], "manifest_sha256": hash_payload(payload), "state": row["state"],
            "phase": progress.get("phase", "PREPARED"), "inflight": progress.get("inflight"),
            "post_id": progress.get("post_id"), "media_id": progress.get("media_id"),
            "bytes_confirmed": progress.get("bytes_confirmed", 0), "polls": progress.get("polls", 0),
            "identities": progress.get("identities", 0), "last_error": row["last_error"]}


def status(engine, *, account, job_id):
    with engine.connect() as conn:
        return _view(_row(conn, account, job_id))


def cancel(engine, *, account, job_id):
    with write_transaction(engine) as conn:
        _row(conn, account, job_id)
        cancel_in(conn, job_id, reason="X operator stopped the pilot.", x_account=account)
        return _view(_row(conn, account, job_id))


def prepare(engine, paths, *, account, item_id, edit_id, artifact_id, decision_id, rights_version,
            sha256, user_id, text):
    """Make one local reservation per account, clip and numeric X user. No remote activity."""
    if not isinstance(user_id, str) or not _id.fullmatch(user_id):
        raise ReviewError("X_USER_INVALID", "Supply the numeric X user ID.", 422)
    # A deliberately short pilot caption fits even at the maximum X character weight.
    if (not isinstance(text, str) or not text.strip() or len(text) > 120
            or not all(ch.isprintable() or ch == "\n" for ch in text)):
        raise ReviewError("X_TEXT_INVALID", "Supply the exact pilot caption (1–120 characters).", 422)
    checked = check_publication_master(engine, paths, account, item_id, edit_id, artifact_id)
    with write_transaction(engine) as conn:
        binding = confirm_publication_master(conn, account, checked)
        if (type(rights_version) is not int or binding["rights_class"] != "OWN"
                or (decision_id, rights_version, sha256) !=
                   (binding["decision_id"], binding["rights_version"], binding["sha256"])):
            raise ReviewError("X_BINDING_CHANGED", "The pilot requires this exact approval and current OWN rights.")
        if not 0 < checked.size_bytes <= MAX_SIZE or not checked.rel_path.lower().endswith(".mp4"):
            raise ReviewError("X_MEDIA_LIMIT", "The pilot accepts one approved MP4 up to 16 MiB.")
        run_id = conn.execute(select(ContentItem.pipeline_run_id).where(ContentItem.id == item_id,
                              ContentItem.account_id == account)).scalar_one()
        payload = {**binding, "account_id": account, "run_id": run_id, "size_bytes": checked.size_bytes,
                   "user_id": user_id, "text": text}
        key = hash_payload([X_UPLOAD_STAGE, account, item_id, user_id])
        job = enqueue_in(conn, JobSpec(X_UPLOAD_STAGE, ResourceClass.PUB, payload, account_id=account,
                                       pipeline_id=run_id, idempotency_key=key, max_attempts=3))
        row = _row(conn, account, job.job_id)
        if row["payload"] != payload:
            raise ReviewError("X_ATTEMPT_EXISTS", "A different manifest already owns this clip and X destination.")
        return _view(row)


def _manifest(engine, account, job_id, digest):
    view = status(engine, account=account, job_id=job_id)
    if digest != view["manifest_sha256"] or view["account_id"] != account:
        raise ReviewError("X_MANIFEST_CHANGED", "Confirm the original job and manifest SHA-256.")
    return view


def _checked(engine, paths, account, view):
    checked = check_publication_master(engine, paths, account, view["content_item_id"],
                                       view["edit_version_id"], view["artifact_id"])
    if any(view.get(k) != v for k, v in checked.binding.items()) or checked.size_bytes != view["size_bytes"]:
        raise ReviewError("X_BINDING_CHANGED", "Approval, rights or master differ from the confirmed manifest.")
    return checked


def preflight(engine, paths, *, account, job_id, manifest_sha256):
    view = _manifest(engine, account, job_id, manifest_sha256)
    _checked(engine, paths, account, view)
    return view


class _Transfer:
    """No DB transaction spans a wire call. Commit intent first and acknowledge each exact response."""

    def __init__(self, engine, lease, checked, view):
        self.engine = engine
        self.lease = lease
        self.checked = checked
        self.view = view

    def _current(self, conn):
        row = _row(conn, self.view["account_id"], self.lease.job_id)
        if (row["state"] != S.RUNNING or row["lease_token"] != self.lease.token
                or row["lease_expires_at"] <= utcnow()):
            raise LeaseLost("X operator lease no longer active.")
        return row

    def before(self, operation, *, write=False):
        with write_transaction(self.engine) as conn:
            row = self._current(conn)
            if kill_switch_engaged(conn):
                raise ReviewError("KILL_SWITCH", "Factory is stopped.")
            confirm_publication_master(conn, self.view["account_id"], self.checked)
            p = dict(row["result"] or {})
            if p.get("inflight"):
                raise ReviewError("X_OUTCOME_UNKNOWN", "The previous write has no acknowledgement.")
            if write:
                p.update(inflight=operation, claim=new_ulid())
            elif operation in ("identities", "polls"):
                limit = MAX_IDENTITIES if operation == "identities" else MAX_POLLS
                if p.get(operation, 0) >= limit:
                    raise ReviewError("X_CALL_LIMIT", "The authorised pilot call limit has been reached.")
                p[operation] = p.get(operation, 0) + 1
            now = utcnow()
            # The native consent dialog can stay open for two minutes before token exchange.
            ttl = 240 if operation == "identities" else 120
            conn.execute(update(_jobs).where(_jobs.c.id == row["id"]).values(
                result=p, updated_at=now, heartbeat_at=now, lease_expires_at=now + timedelta(seconds=ttl)))
            return p

    def record(self, **changes):
        with write_transaction(self.engine) as conn:
            row = self._current(conn)
            p = {**(row["result"] or {}), **changes, "inflight": None}
            p.pop("claim", None)
            conn.execute(update(_jobs).where(_jobs.c.id == row["id"]).values(result=p, updated_at=utcnow()))
            return p

    def receipt(self, claim, post_id):
        if not isinstance(post_id, str) or not _id.fullmatch(post_id):
            raise XWireError("X_INVALID_ID")
        with write_transaction(self.engine) as conn:
            row = _row(conn, self.view["account_id"], self.lease.job_id)
            p = dict(row["result"] or {})
            if (row["state"] not in (S.RUNNING, S.PUBLISH_STATUS_UNKNOWN) or p.get("inflight") != "POST"
                    or p.get("claim") != claim or hash_payload(row["payload"]) != self.view["manifest_sha256"]):
                raise LeaseLost("X receipt does not match the original post request.")
            check_transition(row["state"], S.COMPLETED)
            p.pop("claim")
            p.update(phase="POST_CONFIRMED", inflight=None, post_id=post_id)
            now = utcnow()
            conn.execute(update(_jobs).where(_jobs.c.id == row["id"]).values(
                state=S.COMPLETED.value, result=p, finished_at=now, updated_at=now, last_error=None,
                error_class=None, lease_owner=None, lease_token=None, lease_expires_at=None))

    def processing(self, response):
        if response.state == "failed":
            self.record(phase="MEDIA_FAILED")
            raise ReviewError("X_PROCESSING_FAILED", "X reported media processing failure.")
        if response.state == "succeeded":
            return self.record(phase="MEDIA_READY")
        if response.state not in ("pending", "in_progress"):
            raise XWireError("X_INVALID_PROCESSING")
        return self.record(phase="PROCESSING", next_poll=utcnow().timestamp() + response.check_after_secs)

    def run(self, client, master, queue):
        p = self.before("identities")
        authorize = getattr(client, "authorize", None)
        if authorize is not None:
            authorize()
            self.before("identity_after_consent")
        if client.me() != self.view["user_id"]:
            raise ReviewError("X_ACCOUNT_MISMATCH", "The consent belongs to a different X account.")
        size = self.checked.size_bytes
        if not p.get("media_id"):
            self.before("INITIALIZE", write=True)
            media_id = client.initialize(size)
            if not isinstance(media_id, str) or not _id.fullmatch(media_id):
                raise XWireError("X_INVALID_ID")
            p = self.record(phase="UPLOADING", media_id=media_id, bytes_confirmed=0)
        media_id = p["media_id"]
        offset = p["bytes_confirmed"]
        master.seek(offset)
        while offset < size:
            block = master.read(min(CHUNK_SIZE, size - offset))
            if len(block) != min(CHUNK_SIZE, size - offset):
                raise ReviewError("X_MASTER_CHANGED", "The staged master is incomplete.")
            self.before("APPEND", write=True)
            client.append(media_id, offset // CHUNK_SIZE, block)
            offset += len(block)
            p = self.record(phase="UPLOADING", bytes_confirmed=offset)
        if p["phase"] == "UPLOADING":
            self.before("FINALIZE", write=True)
            p = self.processing(client.finalize(media_id))
        while p["phase"] == "PROCESSING":
            delay = max(0, p["next_poll"] - utcnow().timestamp())
            if delay > 30:
                queue.defer(self.lease, delay, reason="Waiting for X media processing.")
                return
            time.sleep(delay)
            self.before("polls")
            p = self.processing(client.status(media_id))
        if p["phase"] != "MEDIA_READY":
            raise ReviewError("X_MEDIA_NOT_READY", "The stored media is not ready to post.")
        claim = self.before("POST", write=True)["claim"]
        self.receipt(claim, client.create_post(self.view["text"], media_id))


def execute(engine, paths, *, account, job_id, manifest_sha256, client):
    """Drive only the operator-selected job. Terminal/unknown attempts never issue another request."""
    view = _manifest(engine, account, job_id, manifest_sha256)
    queue = JobQueue(engine, lease_ttl_s=120)
    queue.reclaim_expired_x(job_id)
    view = status(engine, account=account, job_id=job_id)
    if view["state"] not in LEASABLE:
        return view
    checked = _checked(engine, paths, account, view)
    lease = queue.lease(new_ulid(), ResourceClass.PUB, job_id=job_id, x_account=account)
    if lease is None:
        return status(engine, account=account, job_id=job_id)
    try:
        queue.start(lease)
        transfer = _Transfer(engine, lease, checked, view)
        with verified_master(paths, account, checked.rel_path, checked.size_bytes, checked.binding["sha256"]) as master:
            transfer.run(client, master, queue)
    except LeaseLost:
        pass  # Cancellation/recovery owns the durable outcome.
    except (ReviewError, XWireError, OSError) as exc:
        try:
            code = getattr(exc, "code", "X_TRANSPORT_ERROR")
            if code in ("X_TRANSPORT_UNCERTAIN", "X_TRANSPORT_ERROR", "X_ACCOUNT_MISMATCH",
                        "X_CONSENT_DENIED", "X_CONSENT_EXPIRED", "X_BROWSER_UNAVAILABLE", "X_LOOPBACK_UNAVAILABLE"):
                # defer parks a pending write as UNKNOWN. A read can be resumed only by the operator.
                queue.defer(lease, 0, reason=code)
            else:
                queue.fail(lease, code, error_class=ErrorClass.PERMANENT)
        except LeaseLost:
            pass
    return status(engine, account=account, job_id=job_id)
