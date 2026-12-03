"""Explicit worker entry point for private resumable initiation. No media bytes are transferred here."""
import re
from collections.abc import Callable

import httpx
from sqlalchemy import Connection

from factory.backend.discovery.quota import Ticket
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services import publication_attempts as submissions
from factory.backend.services.youtube_upload_sessions import UploadSessions


def private_upload_request(metadata: bytes, size: int, access_token: str) -> httpx.Request:
    """Build the single resumable request shared by the operator path and offline protocol fixture."""
    return httpx.Request(
        "POST", "https://www.googleapis.com/upload/youtube/v3/videos",
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={"Authorization": f"Bearer {access_token}", "Accept-Encoding": "identity",
                 "Content-Type": "application/json; charset=UTF-8",
                 "Content-Length": str(len(metadata)), "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(size)},
        content=metadata, extensions={"timeout": {"connect": 5.0, "read": 10.0, "write": 10.0, "pool": 5.0}},
    )


def initiate_private_upload(sessions: UploadSessions, paths: MediaPaths, job_id: str, lease_token: str,
                            grant: submissions.UploadGrant, *, access_token: str, transport: httpx.BaseTransport,
                            reserve_in: Callable[[Connection, str], Ticket]) -> submissions.ClaimedSubmission:
    """An explicit caller supplies the bound grant, its bearer and a single-attempt transport."""
    if grant.credential != "OAUTH":
        raise ReviewError("UPLOAD_AUTHORIZATION_REQUIRED", "The upload transport requires an OAuth grant.", 403)
    if not isinstance(access_token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", access_token):
        raise ValueError("Invalid upload authorization")

    def initiate(metadata: bytes, size: int) -> httpx.Response:
        request = private_upload_request(metadata, size, access_token)
        return transport.handle_request(request)

    return sessions.begin(paths, job_id, lease_token, grant, reserve_in=reserve_in, initiate=initiate,
                          require_confirmed_package=True)
