"""Operator-only acceptance path for one confirmed private package and one existing business job."""
from contextlib import nullcontext

from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.database.models import Account, PublicationAttempt, YouTubePackageMarker, YouTubeTransfer
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services import publication_attempts as attempts, publications, youtube_markers
from factory.backend.services.youtube_upload_credential import bind_upload_credential
from factory.backend.services.youtube_upload_sessions import UploadSessions
from factory.backend.services.youtube_verification import WindowsVault
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.private_upload import PrivateUploadWorker, exclusive_upload
from factory.backend.workers.runner import Worker


def private_session(settings, engine, *, account: str, confirmation: dict, master_sha256: str, action: str,
                    quota_config, consent=None, transport=None, vault=None) -> dict:
    if action not in ("check", "send", "resume"):
        raise ValueError("Unknown private session action")
    if (not isinstance(confirmation, dict) or set(confirmation) != {"confirmed", "receipt", "video", "marker"}
            or confirmation.get("confirmed") is not True):
        raise ReviewError("CONFIRMATION_REQUIRED", "Provide the original confirmed private package.")
    receipt = confirmation.get("receipt")
    names = ("id", "connection_id", "content_item_id", "edit_version_id", "sha256")
    if (not isinstance(receipt, dict) or any(not isinstance(receipt.get(k), str) for k in names)
            or type(receipt.get("generation")) is not int or receipt["sha256"] != master_sha256):
        raise ReviewError("READINESS_CHANGED", "Check the confirmation and expected master digest.")
    video = attempts._private_package(confirmation)
    # Repeated clicks in separate processes cannot open a second consent window for this package.
    guard = nullcontext() if action == "check" else exclusive_upload(settings, "Operator", [account, receipt["id"]])
    with guard:
        return _run(settings, engine, account, receipt, video, confirmation["marker"], action, quota_config,
                    consent, transport, vault)


def _run(settings, engine, account, receipt, video, marker, action, quota_config, consent, transport, vault):
    connection_id = receipt["connection_id"]
    with engine.connect() as conn:
        account_id = conn.scalar(select(Account.id).where(Account.slug == account))
    if account_id is None:
        raise ReviewError("ACCOUNT_NOT_FOUND", "Unknown account.", 404)
    paths = MediaPaths(settings.media_dir)

    def checked(*, write=False):
        return publications.checked_preparation(engine, paths, account_id, receipt["content_item_id"],
                receipt["edit_version_id"], connection_id, receipt["generation"], write=write)

    def validate(conn, current):
        if receipt != current:
            raise ReviewError("READINESS_CHANGED", "The supplied confirmation no longer identifies this preparation.")
        if kill_switch_engaged(conn):
            raise ReviewError("SUBMISSION_STOPPED", "Publishing is stopped.")
        if not {"channels.list", "videos.insert", "resumable.chunk", "resumable.status"} <= quota_config.operations.keys():
            raise ReviewError("RECOVERY_QUOTA_UNCONFIGURED", "Verify the costs of status and media PUTs.")
        channel = publications._selected_channel(conn, account_id, connection_id)
        youtube_markers.check_claim(conn, current["id"], current["generation"], hash_payload(video),
                                    video["snippet"]["description"], require_confirmed=True)
        confirmed_marker = conn.scalar(select(YouTubePackageMarker.marker).where(
            YouTubePackageMarker.publication_id == current["id"], YouTubePackageMarker.generation == current["generation"],
            YouTubePackageMarker.confirmed.is_(True)))
        if marker != confirmed_marker:
            raise ReviewError("MARKED_PACKAGE_CHANGED", "The confirmation has a different recovery marker.")
        return channel

    with checked() as (conn, current):
        channel = validate(conn, current)
        original = conn.execute(select(PublicationAttempt.quota_id, PublicationAttempt.job_id, PublicationAttempt.state,
                        PublicationAttempt.package_sha256, PublicationAttempt.session_uri_sha256, YouTubeTransfer.stopped,
                        YouTubeTransfer.acknowledged, PublicationAttempt.size_bytes)
                .outerjoin(YouTubeTransfer, YouTubeTransfer.job_id == PublicationAttempt.job_id)
                .where(PublicationAttempt.publication_id == current["id"])).one_or_none()
    if action == "check":
        result = {"checked": True, "publication_id": current["id"], "generation": current["generation"],
                "channel_id": channel, "master_sha256": current["sha256"], "existing_state": original.state if original else None}
        if original is not None and original.stopped is not None:
            result["transfer"] = {"acknowledged_bytes": original.acknowledged, "total_bytes": original.size_bytes,
                                  "stopped": original.stopped}
        return result
    if action == "send" and original is not None:
        raise ReviewError("SUBMISSION_ALREADY_CLAIMED", "Inspect the original job before taking any action.")
    if action == "resume" and (not original or original.state != "PUBLISH_STATUS_UNKNOWN"
                                or original.package_sha256 != hash_payload(video)):
        raise ReviewError("ATTEMPT_NOT_PARKED", "There is no matching uncertain upload to continue.")
    if action == "resume":
        if original.stopped is None:
            raise ReviewError("TRANSFER_UNTRACKED", "This attempt has no transfer journal.")
        if original.stopped:
            raise ReviewError("TRANSFER_STOPPED", "Further media transfer was stopped.")
        if not original.session_uri_sha256:
            raise ReviewError("SESSION_UNAVAILABLE", "The original upload session is unavailable.")
    if transport is None or consent is None:
        raise ValueError("Explicit transport and operator consent are required")
    store = WindowsVault() if vault is None else vault
    client_id = settings.youtube_oauth_client_id
    if not client_id:
        raise ReviewError("CLIENT_NOT_CONFIGURED", "A Google desktop OAuth client is required.")
    credential = bind_upload_credential(engine, account_id, connection_id, client_id=client_id, transport=transport,
            consent=consent, client_secret=store.read(f"AIContentFactory/YouTube/{client_id}", "desktop-client"),
            quota_config=quota_config, actor="cli")
    service = PrivateUploadWorker(settings, UploadSessions(engine, vault=store), credential,
                                  transport=transport, quota_config=quota_config)
    if action == "resume":
        result = service.resume(current["id"], original.quota_id, actor="cli")
        return {"job_id": original.job_id, "state": result.state, "reason": result.reason, "video_id": result.video_id}
    with checked(write=True) as (conn, current):
        if validate(conn, current) != credential.grant.channel_id:
            raise ReviewError("CHANNEL_SELECTION_CHANGED", "The selected channel changed.")
        if conn.scalar(select(PublicationAttempt.job_id).where(PublicationAttempt.publication_id == current["id"])):
            raise ReviewError("SUBMISSION_ALREADY_CLAIMED", "This publication already has an original attempt.")
        spec = JobSpec(stage=attempts.STAGE, resource_class=ResourceClass.PUB, account_id=account_id,
                       payload={"publication_id": current["id"], "generation": current["generation"], "video": video,
                                "connection_id": connection_id, "channel_id": channel})
        enqueued = enqueue_in(conn, spec)
    worker = Worker(settings, engine, ResourceClass.PUB, max_jobs=1, idle_exit_s=0,
                    handlers=load_handlers(private_upload=service))
    worker.run(job_id=enqueued.job_id)
    job = JobQueue(engine).get(enqueued.job_id)
    return {"job_id": enqueued.job_id, "state": job["state"], "result": job["result"]}
