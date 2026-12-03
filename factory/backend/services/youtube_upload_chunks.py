"""Private master snapshot and a single media PUT to an explicitly supplied, bound upload session."""
import hashlib
import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile
from typing import BinaryIO, Literal

import httpx

from factory.backend.discovery.youtube import CHANNEL_ID_RE, classify_error, error_reason
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services.youtube_reconciliation import session_received_bytes, uploaded_video_id
from factory.backend.services.youtube_recovery_reader import validate_session_uri

# YouTube requires a fixed multiple of 256 KiB for every non-final chunk in a session.
CHUNK_SIZE = 8 * 1024 * 1024
_MAX_REPLY = 1024 * 1024


def _changed() -> ReviewError:
    return ReviewError("RENDER_UNAVAILABLE", "The approved master is unavailable or its bytes changed.")


@contextmanager
def verified_master(paths: MediaPaths, account_id: str, rel_path: str, size_bytes: int, sha256: str, *,
                    check_cancelled: Callable[[], None] | None = None, directory: Path | None = None) -> Iterator[BinaryIO]:
    """Stage only the approved bytes. Source rewrites after validation cannot change later chunks."""
    if type(size_bytes) is not int or size_bytes <= 0 or not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise _changed()
    path = paths.resolve_rel(account_id, rel_path)
    with TemporaryFile(mode="w+b", dir=directory) as snapshot:
        try:
            if not path.is_file() or path.stat().st_size != size_bytes:
                raise _changed()
            digest = hashlib.sha256()
            with path.open("rb") as source:
                remaining = size_bytes
                while remaining:
                    if check_cancelled is not None:
                        check_cancelled()
                    block = source.read(min(CHUNK_SIZE, remaining))
                    if not block:
                        raise _changed()
                    snapshot.write(block)
                    digest.update(block)
                    remaining -= len(block)
                if source.read(1) or digest.hexdigest() != sha256:
                    raise _changed()
            snapshot.seek(0)
        except OSError:
            raise ReviewError("STORAGE_UNAVAILABLE", "The upload master could not be prepared.", 503) from None
        yield snapshot


def read_chunk(master: BinaryIO, start: int, total: int) -> bytes:
    if type(start) is not int or type(total) is not int or not 0 <= start < total:
        raise ValueError("Invalid upload cursor")
    size = min(CHUNK_SIZE, total - start)
    master.seek(start)
    content = master.read(size)
    if len(content) != size:
        raise _changed()
    return content


@dataclass(frozen=True)
class ChunkReply:
    status: int
    received_bytes: int | None = None
    body: dict | None = None


class ChunkOutcomeUnknown(ReviewError):
    """An unusable acknowledgement can still supply an HTTP status or a provider quota signal."""

    def __init__(self, http_status: int | None = None, *,
                 ledger_outcome: Literal["ERROR", "QUOTA_EXCEEDED", "NOT_SENT"] = "ERROR"):
        super().__init__("CHUNK_OUTCOME_UNKNOWN", "Check the original upload session before sending more bytes.")
        self.http_status = http_status
        self.ledger_outcome = ledger_outcome


def upload_response_object(response: httpx.Response) -> dict | None:
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        return None
    payload = bytearray()
    for block in response.iter_bytes(chunk_size=64 * 1024):
        if len(payload) + len(block) > _MAX_REPLY:
            return None
        payload.extend(block)
    try:
        value = json.loads(payload)
    except (UnicodeError, ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def send_chunk(transport: httpx.BaseTransport, session_uri: str, access_token: str, *,
               start: int, total: int, content: bytes, channel_id: str) -> ChunkReply:
    """Write exactly one contiguous range. Only authenticated positive progress or a final receipt is usable."""
    uri = validate_session_uri(session_uri)
    if not isinstance(access_token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", access_token):
        raise ValueError("Invalid upload authorization")
    if not isinstance(channel_id, str) or not CHANNEL_ID_RE.fullmatch(channel_id):
        raise ValueError("Invalid upload destination")
    if (type(start) is not int or type(total) is not int or not 0 <= start < total
            or not isinstance(content, bytes) or len(content) != min(CHUNK_SIZE, total - start)):
        raise ValueError("Invalid upload chunk")
    end = start + len(content)
    request = httpx.Request("PUT", uri, content=content, headers={
        "Authorization": f"Bearer {access_token}", "Content-Length": str(len(content)), "Content-Type": "video/mp4",
        "Content-Range": f"bytes {start}-{end - 1}/{total}", "Accept-Encoding": "identity",
    }, extensions={"timeout": {"connect": 5.0, "read": 30.0, "write": 30.0, "pool": 5.0}})
    status = None
    try:
        response = transport.handle_request(request)
        try:
            status = response.status_code
            if status == 308:
                if "Location" in response.headers or "Retry-After" in response.headers:
                    raise ChunkOutcomeUnknown(status)
                received = session_received_bytes(response.headers.get("Range"), total)
                if received is None or not start < received <= end:
                    raise ChunkOutcomeUnknown(status)
                return ChunkReply(308, received_bytes=received)
            if end == total and status in (200, 201):
                video = upload_response_object(response)
                if uploaded_video_id(video, channel_id) is not None:
                    return ChunkReply(status, body=video)
            if status >= 400:
                error = classify_error(status, error_reason(upload_response_object(response)))
                raise ChunkOutcomeUnknown(status, ledger_outcome=(
                    "QUOTA_EXCEEDED" if error.code == "PROVIDER_QUOTA_EXHAUSTED" else "ERROR"))
            raise ChunkOutcomeUnknown(status)
        finally:
            response.close()
    except ChunkOutcomeUnknown:
        raise
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        # Once any response arrived the provider may have charged the request even if reading its body failed.
        raise ChunkOutcomeUnknown(status, ledger_outcome="NOT_SENT" if status is None else "ERROR") from None
    except Exception:
        # Transport/decoder errors may carry the secret session URL or bearer in the exception.
        raise ChunkOutcomeUnknown(status) from None
