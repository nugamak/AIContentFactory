"""Worker-side capture and read-only reconciliation of the original YouTube resumable session."""
from collections.abc import Callable

import httpx
from sqlalchemy import Connection, Engine, select, update

from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.database.base import write_transaction
from factory.backend.database.models import (
    PlatformConnection, Publication, PublicationAttempt, QuotaLedgerEntry, YouTubePackageMarker, YouTubeTransfer,
    YouTubeUploadObservation,
)
from factory.backend.discovery.config import YouTubeConfig
from factory.backend.discovery.quota import QuotaGuard, Ticket
from factory.backend.discovery.youtube import VIDEO_ID_RE, classify_error, error_reason
from factory.backend.jobs.queue import complete_accepted_upload_in
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services import audit, publication_attempts as submissions
from factory.backend.services.youtube_google import VerificationError
from factory.backend.services.youtube_reconciliation import Attempt, Evidence, reconcile_unknown
from factory.backend.services.youtube_recovery_reader import YouTubeRecoveryReader, validate_session_uri
from factory.backend.services.youtube_upload_chunks import upload_response_object
from factory.backend.services.youtube_verification import ChannelVerification, WindowsVault
from factory.backend.settings import Settings
from factory.backend.workers.gpu_lock import MutexResult, _make_mutex


class UploadSessions:
    def __init__(self, engine: Engine, *, vault=None):
        self.engine = engine
        self.vault = WindowsVault() if vault is None else vault

    @staticmethod
    def _receipt(conn: Connection, grant: submissions.UploadGrant, publication_id: str, quota_id: str):
        if grant.credential not in ("OAUTH", "FIXTURE") or submissions.UPLOAD_SCOPE not in grant.scopes:
            raise ReviewError("UPLOAD_AUTHORIZATION_REQUIRED", "Original upload authority required.", 403)
        a, p = PublicationAttempt, Publication
        m = YouTubePackageMarker
        row = conn.execute(select(
            a.publication_id, a.quota_id, a.job_id, a.video_id, a.generation, a.channel_id,
            a.size_bytes, a.sha256, a.package_sha256,
            a.lease_digest, a.state, a.session_uri_sha256, p.account_id, p.connection_id,
            PlatformConnection.selected, PlatformConnection.channel_id.label("connection_channel_id"), m.marker, m.description_sha256,
        ).join_from(a, p, p.id == a.publication_id).join(PlatformConnection, PlatformConnection.id == p.connection_id
        ).join(QuotaLedgerEntry, QuotaLedgerEntry.id == a.quota_id).outerjoin(m,
            (m.publication_id == a.publication_id) & (m.generation == a.generation) &
            (m.package_sha256 == a.package_sha256) & m.confirmed.is_(True)).where(
            p.account_id == grant.account_id, p.connection_id == grant.connection_id, a.channel_id == grant.channel_id,
            a.publication_id == publication_id, a.quota_id == quota_id, QuotaLedgerEntry.account_id == grant.account_id,
            QuotaLedgerEntry.credential == grant.credential,
        )).one_or_none()
        if row is None:
            raise ReviewError("ATTEMPT_NOT_FOUND", "Unknown submission for this account and destination.", 404)
        return row

    @staticmethod
    def _locator(row) -> str:
        identity = [row.account_id, row.connection_id, row.channel_id, row.publication_id, row.generation, row.quota_id]
        return "AIContentFactory/YouTube/resumable/" + hash_payload(identity)

    def capture(self, grant: submissions.UploadGrant, claim: submissions.ClaimedSubmission, lease_token: str,
                response: httpx.Response) -> None:
        """Record the original initiation response, including when it arrives after lease loss."""
        locations = response.headers.get_list("location")
        if response.status_code != 200 or len(locations) != 1:
            raise ReviewError("SESSION_UNCONFIRMED", "YouTube did not identify one resumable session.")
        try:
            uri = validate_session_uri(locations[0])
        except ValueError:
            raise ReviewError("SESSION_UNCONFIRMED", "Unrecognized resumable session address.") from None
        digest = sha256_hex(uri)
        with write_transaction(self.engine) as conn:
            row = self._receipt(conn, grant, claim.publication_id, claim.quota_id)
            if (row.state not in ("SUBMITTING", "PUBLISH_STATUS_UNKNOWN") or row.lease_digest != sha256_hex(lease_token)
                    or row.channel_id != claim.channel_id or row.size_bytes != claim.size_bytes
                    or row.sha256 != claim.master_sha256 or row.package_sha256 != sha256_hex(claim.metadata)):
                raise ReviewError("ATTEMPT_CHANGED", "The response does not belong to the original submission.")
            if row.session_uri_sha256 is not None and row.session_uri_sha256 != digest:
                raise ReviewError("SESSION_CONFLICT", "A different session was already recorded.")
            if row.session_uri_sha256 is None:
                conn.execute(update(PublicationAttempt).where(PublicationAttempt.publication_id == row.publication_id)
                             .values(session_uri_sha256=digest))
        # The durable digest wins even if the vault write fails or the worker dies here.
        locator = self._locator(row)
        stored = self.vault.read(locator, "session")
        if stored == uri:
            return
        if stored is not None:
            raise ReviewError("SESSION_CONFLICT", "The existing vault record belongs to a different session.")
        self.vault.write(locator, "session", uri)
        if self.vault.read(locator, "session") != uri:
            raise ReviewError("SESSION_UNAVAILABLE", "The original session could not be verified in the vault.")

    def begin(self, paths: MediaPaths, job_id: str, lease_token: str, grant: submissions.UploadGrant, *,
              reserve_in: Callable[[Connection, str], Ticket],
              initiate: Callable[[bytes, int], httpx.Response],
              require_confirmed_package: bool = False) -> submissions.ClaimedSubmission:
        """Call the supplied transport once with approved metadata and byte count. No automatic transport."""
        claim = submissions.claim_submission(self.engine, paths, job_id, lease_token, grant, reserve_in=reserve_in,
                                             require_confirmed_package=require_confirmed_package)
        quota_exhausted = False
        try:
            response = initiate(claim.metadata, claim.size_bytes)
            try:
                if response.status_code == 403:
                    reason = error_reason(upload_response_object(response))
                    quota_exhausted = classify_error(403, reason).code == "PROVIDER_QUOTA_EXHAUSTED"
                self.capture(grant, claim, lease_token, response)
            finally:
                response.close()
        except Exception:
            submissions.mark_response_unknown(self.engine, grant.account_id, claim.publication_id, claim.quota_id,
                                              insert_quota_exhausted=quota_exhausted)
            raise ReviewError("SESSION_OUTCOME_UNKNOWN", "The original session needs reconciliation.") from None
        return claim

    def reconcile(self, grant: submissions.UploadGrant, publication_id: str, quota_id: str, *, access_token: str,
                  transport: httpx.BaseTransport, quota_config: YouTubeConfig, page_budget: int = 0,
                  playlist_verification: ChannelVerification | None = None) -> Evidence:
        """Probe the original session, with an explicit, separately authorized playlist observation when eligible."""
        if type(page_budget) is not int or not 0 <= page_budget <= 20:
            raise ValueError("Expected a playlist page budget from 0 to 20")
        with write_transaction(self.engine) as conn:
            row = self._receipt(conn, grant, publication_id, quota_id)
            if row.state != "PUBLISH_STATUS_UNKNOWN":
                return Evidence("UNKNOWN", "ATTEMPT_NOT_UNCERTAIN")
            check_id = conn.execute(YouTubeUploadObservation.__table__.insert().values(job_id=row.job_id)
                                    ).inserted_primary_key[0]

        def changed(conn: Connection) -> Evidence | None:
            try:
                current = self._receipt(conn, grant, publication_id, quota_id)
            except ReviewError as exc:
                if exc.code == "ATTEMPT_NOT_FOUND":
                    return Evidence("UNKNOWN", "ATTEMPT_CHANGED")
                raise
            if not row.selected or not current.selected or current.connection_channel_id != current.channel_id:
                return Evidence("UNKNOWN", "CHANNEL_SELECTION_CHANGED")
            if current != row:
                return Evidence("UNKNOWN", "ATTEMPT_CHANGED")
            return None

        if not row.selected or row.connection_channel_id != row.channel_id:
            observed = Evidence("UNKNOWN", "CHANNEL_SELECTION_CHANGED")
        else:
            observed = self._read_evidence(row, access_token, transport, quota_config, grant.credential,
                                           page_budget, playlist_verification, changed)
        with write_transaction(self.engine) as conn:
            observed = changed(conn) or observed
            if observed.state == "REMOTE_VIDEO_FOUND" and observed.reason == "SESSION_VIDEO":
                sent_end = conn.scalar(select(YouTubeTransfer.dispatched_end).where(YouTubeTransfer.job_id == row.job_id))
                if sent_end is not None and sent_end < row.size_bytes:
                    observed = Evidence("UNKNOWN", "UNCONFIRMED_TRANSFER_PREFIX")
            outcome, video_id = "INDETERMINATE", None
            if (observed.state == "REMOTE_VIDEO_FOUND" and observed.reason in ("SESSION_VIDEO", "UPLOADS_MARKER")
                    and isinstance(observed.video_id, str) and VIDEO_ID_RE.fullmatch(observed.video_id)):
                outcome, video_id = "VIDEO_CONFIRMED", observed.video_id
            elif observed.state == "UNKNOWN" and observed.reason == "MARKER_NOT_FOUND":
                outcome = "NO_EVIDENCE"
            conn.execute(update(YouTubeUploadObservation).where(YouTubeUploadObservation.id == check_id)
                         .values(outcome=outcome, video_id=video_id))
        return observed

    def _read_evidence(self, row, access_token: str, transport: httpx.BaseTransport, quota_config: YouTubeConfig,
                       credential: str, page_budget: int, playlist_verification: ChannelVerification | None,
                       changed: Callable[[Connection], Evidence | None]) -> Evidence:
        attempt = Attempt(row.account_id, row.connection_id, row.publication_id, row.generation, row.channel_id,
                          row.size_bytes, uploads_playlist=None, marker=row.marker, description_sha256=row.description_sha256)

        observation = Evidence("UNKNOWN", "NO_BOUND_SESSION")
        if row.session_uri_sha256 is not None:
            try:
                uri = self.vault.read(self._locator(row), "session")
            except VerificationError:
                return Evidence("UNKNOWN", "STORE_UNAVAILABLE")
            if uri is None or sha256_hex(uri) != row.session_uri_sha256:
                return Evidence("UNKNOWN", "SESSION_UNAVAILABLE")
            quota = QuotaGuard(self.engine, quota_config, credential, account_id=row.account_id)
            reader = YouTubeRecoveryReader(attempt, session_uri=uri, access_token=access_token, transport=transport, quota=quota)
            observation = reconcile_unknown(attempt, reader, page_budget=0)
            # This reader has a pinned session and no playlist. Only its HTTP 404 reaches NO_MARKER_BINDING.
            if observation.reason != "NO_MARKER_BINDING":
                return observation
        if not page_budget or playlist_verification is None or not attempt.has_marker_binding:
            return observation
        with self.engine.connect() as conn:
            discarded = changed(conn)
        if discarded:
            return discarded
        try:
            observation = playlist_verification.observe_marked_upload(attempt, page_budget=page_budget)
        except VerificationError as exc:
            observation = Evidence("UNKNOWN", exc.code)
        return observation

    def resolve(self, settings: Settings, grant: submissions.UploadGrant, publication_id: str, quota_id: str, *,
                actor: str, access_token: str, transport: httpx.BaseTransport, quota_config: YouTubeConfig) -> Evidence:
        """Explicit operator action. Only a fresh, booked status response for the original session may settle the job."""
        audit.check_person(actor)
        with self.engine.connect() as conn:
            original = self._receipt(conn, grant, publication_id, quota_id)
            if original.state == "UPLOAD_ACCEPTED":
                return Evidence("REMOTE_VIDEO_FOUND", "EXISTING_RECEIPT", video_id=original.video_id)
            if original.state != "PUBLISH_STATUS_UNKNOWN":
                return Evidence("UNKNOWN", "ATTEMPT_NOT_UNCERTAIN")
        lock_name = "AIContentFactory.YouTube.Reconcile." + hash_payload([grant.account_id, publication_id, quota_id])
        mutex = _make_mutex(lock_name, settings)
        try:
            if mutex.acquire(0) is MutexResult.TIMEOUT:
                return Evidence("UNKNOWN", "ALREADY_CHECKING")
            try:
                found = self.reconcile(grant, publication_id, quota_id, access_token=access_token,
                                       transport=transport, quota_config=quota_config)
                if (found.state != "REMOTE_VIDEO_FOUND" or found.reason != "SESSION_VIDEO"
                        or not found.video_id or not found.read_quota_id):
                    return found
                return self._record_observation(grant, publication_id, quota_id, actor, found)
            finally:
                mutex.release()
        finally:
            mutex.close()

    def _record_observation(self, grant: submissions.UploadGrant, publication_id: str, quota_id: str,
                            actor: str, found: Evidence) -> Evidence:
        with write_transaction(self.engine) as conn:
            row = self._receipt(conn, grant, publication_id, quota_id)
            if row.state == "UPLOAD_ACCEPTED":
                if row.video_id != found.video_id:
                    return Evidence("UNKNOWN", "REMOTE_ID_CONFLICT")
                return Evidence("REMOTE_VIDEO_FOUND", "EXISTING_RECEIPT", video_id=row.video_id)
            if row.state != "PUBLISH_STATUS_UNKNOWN" or not row.session_uri_sha256:
                return Evidence("UNKNOWN", "ATTEMPT_CHANGED")
            if not row.selected or row.connection_channel_id != row.channel_id:
                return Evidence("UNKNOWN", "CHANNEL_SELECTION_CHANGED")
            ledger = QuotaLedgerEntry
            read = conn.scalar(select(ledger.id).where(
                ledger.id == found.read_quota_id, ledger.account_id == row.account_id, ledger.provider == "YOUTUBE",
                ledger.credential == grant.credential, ledger.operation == "resumable.status", ledger.outcome == "OK",
                ledger.http_status.in_((200, 201)), ledger.run_id.is_(None), ledger.profile_id.is_(None)))
            if read is None:
                return Evidence("UNKNOWN", "UNCONFIRMED_STATUS_READ")
            conn.execute(update(PublicationAttempt).where(PublicationAttempt.publication_id == publication_id)
                         .values(state="UPLOAD_ACCEPTED", video_id=found.video_id))
            submissions._finish_transfer_progress(conn, row.job_id)
            complete_accepted_upload_in(conn, row.job_id, publication_id, found.video_id)
            audit.record(conn, actor=actor, action="publication.reconcile", entity_type="PUBLICATION", entity_id=publication_id,
                         detail={"account_id": row.account_id, "generation": row.generation, "source": "SESSION_VIDEO",
                                 "upload_quota_id": quota_id, "read_quota_id": read})
        return found
