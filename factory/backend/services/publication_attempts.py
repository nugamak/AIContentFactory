"""Record the point at which a private upload may start. No transport runs in this module."""
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, select, update

from factory.backend.core.ids import canonical_json, hash_payload, sha256_hex, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job, Publication, PublicationAttempt, QuotaLedgerEntry, YouTubeTransfer
from factory.backend.discovery.quota import Ticket
from factory.backend.discovery.youtube import VIDEO_ID_RE
from factory.backend.jobs import fence
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import LeaseLost
from factory.backend.jobs.queue import YOUTUBE_UPLOAD_STAGE as STAGE
from factory.backend.jobs.queue import complete_accepted_upload_in
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import service as review
from factory.backend.services import publications, youtube_markers

OPERATION = "videos.insert"
UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"


@dataclass(frozen=True)
class UploadGrant:
    """Identity and actual scopes supplied by a trusted credential adapter, never by the job payload."""

    account_id: str
    connection_id: str
    channel_id: str
    scopes: frozenset[str]
    credential: str


@dataclass(frozen=True)
class ClaimedSubmission:
    """The winning invocation's exact private metadata and checked local master."""

    quota_id: str
    publication_id: str
    channel_id: str
    metadata: bytes
    master_rel_path: str
    master_sha256: str
    size_bytes: int


def read_status(engine: Engine, account: str, item_id: str, edit_id: str, connection_id: str) -> dict:
    """An account-scoped snapshot of local submission evidence, independent of today's readiness."""
    query = select(Publication.id, Publication.generation.label("prepared_generation"), PublicationAttempt.state,
                   PublicationAttempt.generation, PublicationAttempt.channel_id, PublicationAttempt.artifact_id,
                   PublicationAttempt.sha256, PublicationAttempt.video_id).outerjoin(
                       PublicationAttempt, PublicationAttempt.publication_id == Publication.id).where(
                       Publication.account_id == account, Publication.content_item_id == item_id,
                       Publication.edit_version_id == edit_id, Publication.connection_id == connection_id)
    with engine.connect() as conn:
        row = conn.execute(query).one_or_none()
    if row is None:
        raise review.ReviewError("PUBLICATION_NOT_FOUND", "Unknown local preparation for this edit and destination.", 404)
    attempt = None
    if row.state is not None:
        attempt = {"state": row.state, "generation": row.generation, "channel_id": row.channel_id,
                   "artifact_id": row.artifact_id, "sha256": row.sha256, "video_id": row.video_id}
    return {"publication_id": row.id, "prepared_generation": row.prepared_generation, "attempt": attempt}


def confirmed_destination(conn: Connection, account: str, publication_id: str, expected_video_id: str) -> tuple[str, str]:
    row = conn.execute(select(Publication.connection_id, PublicationAttempt.state, PublicationAttempt.channel_id,
                              PublicationAttempt.video_id).outerjoin(
        PublicationAttempt, PublicationAttempt.publication_id == Publication.id).where(
            Publication.id == publication_id, Publication.account_id == account)).one_or_none()
    if row is None:
        raise review.ReviewError("PUBLICATION_NOT_FOUND", "Unknown publication for this account.", 404)
    if row.state != "UPLOAD_ACCEPTED" or row.video_id != expected_video_id:
        raise review.ReviewError("RECEIPT_CHANGED", "This video has no matching upload receipt.")
    if publications._selected_channel(conn, account, row.connection_id) != row.channel_id:
        raise review.ReviewError("CHANNEL_SELECTION_CHANGED", "Select the original upload destination.")
    return row.connection_id, row.channel_id


@dataclass(frozen=True)
class PrivateProof:
    artifact_id: str
    sha256: str
    generation: int
    snippet_digest: str


def confirmed_upload(conn: Connection, account: str, publication_id: str, video_id: str) -> tuple[str, str, PrivateProof | None]:
    """Bind the explicit visibility read to the original accepted attempt, never to a later edit."""
    connection, channel = confirmed_destination(conn, account, publication_id, video_id)
    row = conn.execute(select(Publication.content_item_id, Publication.edit_version_id, PublicationAttempt.generation,
                              PublicationAttempt.decision_id, PublicationAttempt.artifact_id, PublicationAttempt.sha256,
                              PublicationAttempt.package_sha256, PublicationAttempt.job_id, Job.payload,
                              YouTubeTransfer.job_id.label("transfer"))
                       .join(PublicationAttempt, PublicationAttempt.publication_id == Publication.id)
                       .outerjoin(Job, (Job.id == PublicationAttempt.job_id) & (Job.account_id == account)
                                  & (Job.stage == STAGE) & (Job.resource_class == "PUB"))
                       .outerjoin(YouTubeTransfer, YouTubeTransfer.job_id == PublicationAttempt.job_id)
                       .where(Publication.account_id == account, Publication.id == publication_id,
                              PublicationAttempt.state == "UPLOAD_ACCEPTED", PublicationAttempt.video_id == video_id,
                              PublicationAttempt.channel_id == channel)).one_or_none()
    changed = review.ReviewError("RECEIPT_CHANGED", "The private upload no longer matches its local evidence.")
    if row is None:
        raise changed
    markers = youtube_markers.markers.c
    marked = conn.execute(select(markers.marker, markers.package_sha256, markers.description_sha256).where(
        markers.publication_id == publication_id, markers.generation == row.generation, markers.confirmed.is_(True)
    )).one_or_none()
    if marked is None and row.transfer is None:
        return connection, channel, None  # Older uploads only have a visibility observation.
    receipt = publications._receipt(conn, account, row.content_item_id, row.edit_version_id, connection)
    payload = row.payload
    if (not receipt or marked is None or any(receipt[key] != getattr(row, key)
            for key in ("generation", "decision_id", "artifact_id", "sha256"))
            or not isinstance(payload, dict) or payload.get("publication_id") != publication_id
            or payload.get("connection_id") != connection or payload.get("channel_id") != channel
            or type(payload.get("generation")) is not int or payload["generation"] != row.generation):
        raise changed
    video = _private_package(payload)
    description = video["snippet"]["description"]
    if (hash_payload(video) != row.package_sha256 or row.package_sha256 != marked.package_sha256
            or marked.description_sha256 != sha256_hex(description) or marked.marker not in description.splitlines()):
        raise changed
    return connection, channel, PrivateProof(row.artifact_id, row.sha256, row.generation, hash_payload(video["snippet"]))


def _bound_job(conn: Connection, job_id: str, token: str, grant: UploadGrant) -> dict:
    job = conn.execute(select(Job.payload).where(
        Job.id == job_id, Job.account_id == grant.account_id, Job.stage == STAGE, Job.resource_class == "PUB",
        Job.state == "RUNNING", fence.job_held(job_id, token))).one_or_none()
    if job is None:
        raise LeaseLost("The publishing job is no longer owned by this worker.")
    payload = job.payload
    if (not isinstance(payload, dict) or payload.get("connection_id") != grant.connection_id
            or payload.get("channel_id") != grant.channel_id or not isinstance(payload.get("publication_id"), str)
            or type(payload.get("generation")) is not int or payload["generation"] < 1):
        raise review.ReviewError("PUBLICATION_JOB_MISMATCH", "The job does not identify this preparation and channel.")
    return payload


def _private_package(payload: dict) -> dict:
    video = payload.get("video")
    if isinstance(video, dict) and set(video) == {"status", "snippet"}:
        status, snippet = video["status"], video["snippet"]
        flags = {"selfDeclaredMadeForKids", "containsSyntheticMedia"}
        if (isinstance(status, dict) and status.get("privacyStatus") == "private"
                and set(status) <= flags | {"privacyStatus"} and all(type(status[k]) is bool for k in flags & status.keys())
                and isinstance(snippet, dict) and set(snippet) == {"title", "description"}):
            title, description = snippet["title"], snippet["description"]
            if (isinstance(title, str) and title.strip() and len(title) <= 100 and isinstance(description, str)
                    and len(description.encode("utf-8")) <= 5000 and all(c not in title and c not in description for c in "<>")):
                return video
    raise review.ReviewError("PRIVATE_PACKAGE_REQUIRED", "The job needs a validated private video package.")


def claim_submission(engine: Engine, paths: MediaPaths, job_id: str, token: str, grant: UploadGrant, *,
                     reserve_in: Callable[[Connection, str], Ticket], require_confirmed_package: bool = False) -> ClaimedSubmission:
    """Return the bound package only to the caller that committed the first submission claim."""
    if grant.credential not in ("FIXTURE", "OAUTH") or UPLOAD_SCOPE not in grant.scopes:
        raise review.ReviewError("UPLOAD_AUTHORIZATION_REQUIRED", "This connection needs permission to upload.", 403)
    with engine.connect() as conn:
        payload = _bound_job(conn, job_id, token, grant)
        p = conn.execute(select(Publication.content_item_id, Publication.edit_version_id).where(
            Publication.id == payload["publication_id"], Publication.account_id == grant.account_id,
            Publication.connection_id == grant.connection_id)).one_or_none()
        if p is None:
            raise review.ReviewError("PUBLICATION_NOT_FOUND", "Unknown preparation for this account and channel.", 404)
        receipt = publications._receipt(conn, grant.account_id, p.content_item_id, p.edit_version_id, grant.connection_id)
    if not receipt or receipt["generation"] != payload["generation"]:
        raise review.ReviewError("PREPARATION_CHANGED", "Prepare the current publication generation.")
    video = _private_package(payload)
    metadata = canonical_json(video).encode("utf-8")
    checked = review.check_publication_master(engine, paths, grant.account_id, p.content_item_id, p.edit_version_id,
                                              receipt["artifact_id"])
    with write_transaction(engine) as conn:
        publications.lock_preparation(conn, grant.account_id, receipt["id"])
        if _bound_job(conn, job_id, token, grant) != payload or kill_switch_engaged(conn):
            raise review.ReviewError("SUBMISSION_STOPPED", "The job changed or the system is stopped.")
        if publications._selected_channel(conn, grant.account_id, grant.connection_id) != grant.channel_id:
            raise review.ReviewError("CHANNEL_SELECTION_CHANGED", "The selected channel changed.")
        if publications._receipt(conn, grant.account_id, p.content_item_id, p.edit_version_id, grant.connection_id) != receipt:
            raise review.ReviewError("PREPARATION_CHANGED", "The preparation changed during the master check.")
        binding = review.confirm_publication_master(conn, grant.account_id, checked)
        if any(binding[k] != receipt[k] for k in ("decision_id", "artifact_id", "sha256", "rights_version", "rights_class")):
            raise review.ReviewError("READINESS_CHANGED", "The preparation needs the current approval and rights.")
        if conn.scalar(select(PublicationAttempt.publication_id).where(PublicationAttempt.publication_id == receipt["id"])):
            raise review.ReviewError("SUBMISSION_ALREADY_CLAIMED", "Reconcile the original attempt before any further upload.")
        package_sha = sha256_hex(metadata)
        youtube_markers.check_claim(conn, receipt["id"], receipt["generation"], package_sha, video["snippet"]["description"],
                                   require_confirmed=require_confirmed_package)
        ticket = reserve_in(conn, OPERATION)
        booked = conn.scalar(select(QuotaLedgerEntry.id).where(
            QuotaLedgerEntry.id == ticket.id, QuotaLedgerEntry.account_id == grant.account_id,
            QuotaLedgerEntry.operation == OPERATION, QuotaLedgerEntry.provider == "YOUTUBE",
            QuotaLedgerEntry.bucket == "VIDEO_UPLOADS", QuotaLedgerEntry.units > 0,
            QuotaLedgerEntry.outcome == "RESERVED", QuotaLedgerEntry.credential == grant.credential,
            QuotaLedgerEntry.run_id.is_(None), QuotaLedgerEntry.profile_id.is_(None)))
        if booked is None:
            raise ValueError("Expected an account-bound reservation for this upload")
        conn.execute(PublicationAttempt.__table__.insert().values(
            publication_id=receipt["id"], generation=receipt["generation"], job_id=job_id, quota_id=ticket.id,
            decision_id=binding["decision_id"], artifact_id=binding["artifact_id"], sha256=binding["sha256"],
            source_artifact_id=binding["source_artifact_id"], size_bytes=checked.size_bytes,
            rights_version=binding["rights_version"], rights_class=binding["rights_class"], channel_id=grant.channel_id,
            package_sha256=package_sha, lease_digest=sha256_hex(token), state="SUBMITTING"))
        if require_confirmed_package:
            conn.execute(YouTubeTransfer.__table__.insert().values(job_id=job_id, acknowledged=0,
                                                                   dispatched_end=0, stopped=False))
    return ClaimedSubmission(ticket.id, receipt["id"], grant.channel_id, metadata, checked.rel_path,
                             binding["sha256"], checked.size_bytes)


def recover_interrupted(engine: Engine, account_id: str, publication_id: str) -> str | None:
    """A lost submitting lease requires reconciliation even if the worker never received a response."""
    with write_transaction(engine) as conn:
        row = conn.execute(select(PublicationAttempt.state, PublicationAttempt.job_id, PublicationAttempt.lease_digest,
                                  Job.lease_token, Job.state.label("job_state")).join(
                                      Publication, Publication.id == PublicationAttempt.publication_id).join(
                                      Job, Job.id == PublicationAttempt.job_id).where(
                                      Publication.account_id == account_id, Publication.id == publication_id)).one_or_none()
        if row is None or row.state != "SUBMITTING":
            return row.state if row else None
        if row.job_state in fence.HELD_STATES and row.lease_token and sha256_hex(row.lease_token) == row.lease_digest:
            return "SUBMITTING"
        conn.execute(update(PublicationAttempt).where(PublicationAttempt.publication_id == publication_id)
                     .values(state="PUBLISH_STATUS_UNKNOWN"))
        return "PUBLISH_STATUS_UNKNOWN"


def _original_attempt(conn: Connection, account: str, publication_id: str, quota_id: str):
    row = conn.execute(select(PublicationAttempt.state, PublicationAttempt.video_id, PublicationAttempt.channel_id,
                              PublicationAttempt.job_id)
                       .join(Publication, Publication.id == PublicationAttempt.publication_id)
                       .where(Publication.account_id == account, Publication.id == publication_id,
                              PublicationAttempt.quota_id == quota_id)).one_or_none()
    if row is None:
        raise review.ReviewError("ATTEMPT_NOT_FOUND", "Unknown submission attempt for this account.", 404)
    return row


def mark_response_unknown(engine: Engine, account: str, publication_id: str, quota_id: str, *,
                          insert_quota_exhausted: bool = False) -> str:
    """Park the original attempt and retain any explicit insert-bucket exhaustion from its response."""
    with write_transaction(engine) as conn:
        original = _original_attempt(conn, account, publication_id, quota_id)
        if insert_quota_exhausted:
            conn.execute(update(QuotaLedgerEntry).where(
                QuotaLedgerEntry.id == quota_id, QuotaLedgerEntry.account_id == account,
                QuotaLedgerEntry.provider == "YOUTUBE", QuotaLedgerEntry.operation == OPERATION,
                QuotaLedgerEntry.bucket == "VIDEO_UPLOADS", QuotaLedgerEntry.outcome == "RESERVED",
            ).values(outcome="QUOTA_EXCEEDED", http_status=403, settled_at=utcnow()))
        if original.state != "SUBMITTING":
            return original.state
        conn.execute(update(PublicationAttempt).where(PublicationAttempt.publication_id == publication_id)
                     .values(state="PUBLISH_STATUS_UNKNOWN"))
        return "PUBLISH_STATUS_UNKNOWN"


def record_accepted_response(engine: Engine, account: str, publication_id: str, quota_id: str, *,
                             http_status: int, video: dict, settle_in: Callable[[Connection, Ticket], None]) -> str:
    """Consume the actual response to the original upload. Recording its outcome needs no live lease."""
    with write_transaction(engine) as conn:
        original = _original_attempt(conn, account, publication_id, quota_id)
        if not isinstance(video, dict):
            raise review.ReviewError("UNCONFIRMED_UPLOAD", "The response lacks a video resource.")
        snippet, status, video_id = video.get("snippet"), video.get("status"), video.get("id")
        if (http_status not in (200, 201) or video.get("kind") != "youtube#video"
                or not isinstance(video_id, str) or not VIDEO_ID_RE.fullmatch(video_id)
                or not isinstance(snippet, dict) or snippet.get("channelId") != original.channel_id
                or not isinstance(status, dict) or status.get("uploadStatus") not in ("uploaded", "processed")):
            raise review.ReviewError("UNCONFIRMED_UPLOAD", "The response does not confirm this channel's video.")
        if original.video_id is not None and original.video_id != video_id:
            raise review.ReviewError("REMOTE_ID_CONFLICT", "This attempt already has a different confirmed video.")
        ticket = Ticket(quota_id, OPERATION)
        ticket.settle("OK", http_status=http_status)
        settle_in(conn, ticket)
        settled = conn.execute(select(QuotaLedgerEntry.outcome, QuotaLedgerEntry.http_status).where(
            QuotaLedgerEntry.id == quota_id, QuotaLedgerEntry.account_id == account)).one()
        if settled != ("OK", http_status):
            raise ValueError("The original upload reservation was not settled")
        if original.video_id is None:
            conn.execute(update(PublicationAttempt).where(PublicationAttempt.publication_id == publication_id)
                         .values(state="UPLOAD_ACCEPTED", video_id=video_id))
        _finish_transfer_progress(conn, original.job_id)
        complete_accepted_upload_in(conn, original.job_id, publication_id, video_id)
        return video_id


def _finish_transfer_progress(conn: Connection, job_id: str) -> None:
    size = select(PublicationAttempt.size_bytes).where(PublicationAttempt.job_id == job_id).scalar_subquery()
    conn.execute(update(YouTubeTransfer).where(YouTubeTransfer.job_id == job_id)
                 .values(acknowledged=size, dispatched_end=size))
