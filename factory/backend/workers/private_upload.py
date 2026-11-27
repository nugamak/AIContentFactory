"""Send only a previously confirmed private package, through its original business-queue attempt."""
from collections.abc import Callable
from contextlib import contextmanager

import httpx
from sqlalchemy import Connection, select, update

from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job, Publication, PublicationAttempt, QuotaLedgerEntry, YouTubeTransfer
from factory.backend.discovery.config import YouTubeConfig
from factory.backend.discovery.quota import QuotaGuard
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import LeaseLost
from factory.backend.pipeline.storage import MediaPaths, check_ulid
from factory.backend.review import service as review
from factory.backend.services import audit, publication_attempts as submissions
from factory.backend.services.youtube_reconciliation import Evidence
from factory.backend.services.youtube_upload_chunks import ChunkOutcomeUnknown, read_chunk, send_chunk, verified_master
from factory.backend.services.youtube_upload_credential import VerifiedUploadCredential
from factory.backend.services.youtube_upload_initiation import initiate_private_upload
from factory.backend.services.youtube_upload_sessions import UploadSessions
from factory.backend.settings import Settings
from factory.backend.workers.context import JobContext
from factory.backend.workers.gpu_lock import MutexResult, _make_mutex


@contextmanager
def exclusive_upload(settings: Settings, operation: str, identity: list[str]):
    mutex = _make_mutex("AIContentFactory.YouTube." + operation + "." + hash_payload(identity), settings)
    try:
        if mutex.acquire(0) is MutexResult.TIMEOUT:
            raise review.ReviewError("TRANSFER_BUSY", "Another worker is handling the original session.")
        try:
            yield
        finally:
            mutex.release()
    finally:
        mutex.close()


class PrivateUploadWorker:
    """Explicitly supply the credential for one destination. No implicit Google transport or OAuth discovery."""

    def __init__(self, settings: Settings, sessions: UploadSessions, credential: VerifiedUploadCredential, *,
                 transport: httpx.BaseTransport, quota_config: YouTubeConfig):
        grant = credential.grant
        if grant.credential != "OAUTH" or submissions.UPLOAD_SCOPE not in grant.scopes:
            raise review.ReviewError("UPLOAD_AUTHORIZATION_REQUIRED", "Upload authorization is required.", 403)
        self.settings, self.sessions, self.grant = settings, sessions, grant
        self.engine = sessions.engine
        self.paths = MediaPaths(settings.media_dir)
        self.transport, self.credential = transport, credential
        self.quota = QuotaGuard(self.engine, quota_config, grant.credential, account_id=grant.account_id)

    def __call__(self, ctx: JobContext) -> dict:
        """JobContext handler for s3.youtube.upload. Queue.start/complete retain ownership of the lease."""
        if ctx.engine is not self.engine or ctx.lease.stage != submissions.STAGE:
            raise ValueError("Unexpected publishing job")
        ctx.check_cancelled()
        self.credential.require_current()
        self.require_priced_transfer()
        claim = initiate_private_upload(self.sessions, self.paths, ctx.lease.job_id, ctx.lease.token, self.grant,
                                        access_token=self.credential.access_token, transport=self.transport,
                                        reserve_in=self.quota.reserve_in)
        with self._exclusive(claim.publication_id, claim.quota_id):
            result = self._drive(claim.publication_id, claim.quota_id, lease=ctx.lease.token,
                                 check_cancelled=ctx.check_cancelled)
        return {"publication_id": claim.publication_id, "video_id": result, "state": "UPLOAD_ACCEPTED"}

    def require_priced_transfer(self) -> None:
        if not {"videos.insert", "resumable.status", "resumable.chunk"} <= self.quota.cfg.operations.keys():
            raise review.ReviewError("RECOVERY_QUOTA_UNCONFIGURED", "Verify initiation, status and media quota before uploading.")

    def _exclusive(self, publication_id: str, quota_id: str):
        # Use the same per-attempt OS mutex as read-and-settle. The OS releases it on process exit.
        return exclusive_upload(self.settings, "Reconcile", [self.grant.account_id, publication_id, quota_id])

    def resume(self, publication_id: str, quota_id: str, *, actor: str) -> Evidence:
        """One explicit continuation of a parked job after a fresh status read. Never initiate a replacement."""
        audit.check_person(actor)
        with self._exclusive(publication_id, quota_id):
            with self.engine.connect() as conn:
                row = self.sessions._receipt(conn, self.grant, publication_id, quota_id)
                if row.state == "UPLOAD_ACCEPTED":
                    return Evidence("REMOTE_VIDEO_FOUND", "EXISTING_RECEIPT", video_id=row.video_id)
                stopped = self._journal(conn, row).stopped
                if stopped:
                    return Evidence("UNKNOWN", "TRANSFER_STOPPED")
                if not self._parked(conn, row):
                    return Evidence("UNKNOWN", "ATTEMPT_NOT_PARKED")
            self.credential.require_current()
            evidence = self.sessions.reconcile(self.grant, publication_id, quota_id, access_token=self.credential.access_token,
                                               transport=self.transport, quota_config=self.quota.cfg)
            if evidence.state == "REMOTE_VIDEO_FOUND" and evidence.reason == "SESSION_VIDEO":
                return self.sessions._record_observation(self.grant, publication_id, quota_id, actor, evidence)
            if evidence.state != "SESSION_INCOMPLETE" or evidence.received_bytes is None:
                return evidence
            self.require_priced_transfer()
            with write_transaction(self.engine) as conn:
                row = self.sessions._receipt(conn, self.grant, publication_id, quota_id)
                journal = self._journal(conn, row)
                booked = conn.scalar(select(QuotaLedgerEntry.id).where(
                    QuotaLedgerEntry.id == evidence.read_quota_id, QuotaLedgerEntry.account_id == self.grant.account_id,
                    QuotaLedgerEntry.credential == self.grant.credential, QuotaLedgerEntry.provider == "YOUTUBE",
                    QuotaLedgerEntry.operation == "resumable.status", QuotaLedgerEntry.http_status == 308,
                    QuotaLedgerEntry.outcome == "OK"))
                offset = evidence.received_bytes
                if not booked or not journal.acknowledged <= offset <= journal.dispatched_end <= row.size_bytes:
                    return Evidence("UNKNOWN", "UNCONFIRMED_TRANSFER_PREFIX")
                if journal.stopped or not self._parked(conn, row) or kill_switch_engaged(conn):
                    return Evidence("UNKNOWN", "TRANSFER_STOPPED")
                conn.execute(update(YouTubeTransfer).where(YouTubeTransfer.job_id == row.job_id)
                             .values(acknowledged=offset, dispatched_end=offset))
                audit.record(conn, actor=actor, action="publication.resume", entity_type="PUBLICATION",
                             entity_id=publication_id, detail={"job_id": row.job_id, "read_quota_id": booked,
                                                               "acknowledged": offset})
            video = self._drive(publication_id, quota_id, lease=None, check_cancelled=lambda: None)
            return Evidence("REMOTE_VIDEO_FOUND", "UPLOAD_RESPONSE", video_id=video)

    @staticmethod
    def _journal(conn: Connection, row):
        entry = conn.execute(select(YouTubeTransfer.__table__).where(YouTubeTransfer.job_id == row.job_id)).one_or_none()
        if entry is None:
            raise review.ReviewError("TRANSFER_UNTRACKED", "This legacy session has no local transfer journal.")
        return entry

    @staticmethod
    def _parked(conn: Connection, row) -> bool:
        return row.state == "PUBLISH_STATUS_UNKNOWN" and conn.scalar(select(Job.state).where(
            Job.id == row.job_id, Job.account_id == row.account_id, Job.stage == submissions.STAGE,
            Job.resource_class == "PUB", Job.lease_token.is_(None))) == "PUBLISH_STATUS_UNKNOWN"

    def _authorized(self, conn: Connection, publication_id: str, quota_id: str, lease: str | None):
        row = self.sessions._receipt(conn, self.grant, publication_id, quota_id)
        journal = self._journal(conn, row)
        if not row.selected or row.connection_channel_id != row.channel_id or not row.marker:
            raise review.ReviewError("READINESS_CHANGED", "The confirmed package or selected channel changed.")
        if journal.stopped or kill_switch_engaged(conn):
            raise review.ReviewError("TRANSFER_STOPPED", "The original transfer is stopped.")
        generation = conn.scalar(select(Publication.generation).where(Publication.id == publication_id))
        if generation != row.generation:
            raise review.ReviewError("PREPARATION_CHANGED", "The preparation changed after submission.")
        if lease is None:
            if not self._parked(conn, row):
                raise review.ReviewError("ATTEMPT_CHANGED", "The original parked job changed.")
        else:
            submissions._bound_job(conn, row.job_id, lease, self.grant)
            if row.state != "SUBMITTING" or row.lease_digest != sha256_hex(lease):
                raise LeaseLost("The original sending lease changed.")
        return row, journal

    def _drive(self, publication_id: str, quota_id: str, *, lease: str | None, check_cancelled: Callable[[], None]) -> str:
        with self.engine.connect() as conn:
            row, journal = self._authorized(conn, publication_id, quota_id, lease)
            attempt = conn.execute(select(Publication.content_item_id, Publication.edit_version_id,
                                          PublicationAttempt.__table__).join_from(Publication, PublicationAttempt,
                    PublicationAttempt.publication_id == Publication.id).where(Publication.id == publication_id)).one()
            item, edit = attempt.content_item_id, attempt.edit_version_id
            subject, binding = review._publication_inputs(conn, row.account_id, item, edit, attempt.artifact_id)
            if any(binding[k] != getattr(attempt, k) for k in
                    ("decision_id", "artifact_id", "sha256", "source_artifact_id", "rights_version", "rights_class")):
                raise review.ReviewError("READINESS_CHANGED", "The preparation no longer matches the original attempt.")
            master = review.CheckedPublicationMaster(binding, subject["rel_path"], row.size_bytes)
        uri = self.sessions.vault.read(self.sessions._locator(row), "session")
        if not uri or sha256_hex(uri) != row.session_uri_sha256:
            raise review.ReviewError("SESSION_UNAVAILABLE", "The pinned upload session is unavailable.")
        offset = journal.acknowledged
        directory = self.settings.temp_dir / check_ulid(row.job_id, "job")
        directory.mkdir(parents=True, exist_ok=True)
        with verified_master(self.paths, row.account_id, master.rel_path, row.size_bytes, row.sha256,
                             check_cancelled=check_cancelled, directory=directory) as snapshot:
            while offset < row.size_bytes:
                check_cancelled()
                content = read_chunk(snapshot, offset, row.size_bytes)
                end = offset + len(content)
                with write_transaction(self.engine) as conn:
                    current, journal = self._authorized(conn, publication_id, quota_id, lease)
                    self.credential.require_current()
                    if (current.session_uri_sha256 != row.session_uri_sha256 or journal.acknowledged != offset
                            or journal.dispatched_end != offset):
                        raise review.ReviewError("TRANSFER_UNCERTAIN", "Check the original session before sending bytes.")
                    review.confirm_publication_master(conn, row.account_id, master)
                    ticket = self.quota.reserve_in(conn, "resumable.chunk")
                    conn.execute(update(YouTubeTransfer).where(YouTubeTransfer.job_id == row.job_id)
                                 .values(dispatched_end=end))
                # Durable intent precedes the wire. A crash on either side requires a fresh remote status.
                try:
                    reply = send_chunk(self.transport, uri, self.credential.access_token, start=offset, total=row.size_bytes,
                                       content=content, channel_id=row.channel_id)
                except ChunkOutcomeUnknown as exc:
                    ticket.settle(exc.ledger_outcome, http_status=exc.http_status)
                    with write_transaction(self.engine) as conn:
                        self.quota.settle_in(conn, ticket)
                    raise
                ticket.settle("OK", http_status=reply.status)
                if reply.status in (200, 201):
                    def settle_both(conn, upload_ticket):
                        self.quota.settle_in(conn, ticket)
                        self.quota.settle_in(conn, upload_ticket)

                    return submissions.record_accepted_response(self.engine, row.account_id, publication_id, quota_id,
                                    http_status=reply.status, video=reply.body, settle_in=settle_both)
                offset = reply.received_bytes
                with write_transaction(self.engine) as conn:
                    self.quota.settle_in(conn, ticket)
                    saved = conn.execute(update(YouTubeTransfer).where(YouTubeTransfer.job_id == row.job_id,
                            YouTubeTransfer.dispatched_end == end, YouTubeTransfer.acknowledged < offset)
                            .values(acknowledged=offset, dispatched_end=offset)).rowcount
                    if saved != 1:
                        raise review.ReviewError("TRANSFER_UNCERTAIN", "The durable upload cursor changed.")
        raise review.ReviewError("UNCONFIRMED_UPLOAD", "No final video receipt is available.")
