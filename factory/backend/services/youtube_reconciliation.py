"""Reconcile a single uncertain YouTube attempt using its bound session, then its uploads marker."""
from dataclasses import dataclass
import re
from typing import Any, Literal, Protocol

from factory.backend.core.ids import sha256_hex
from factory.backend.discovery.provider import ProviderError
from factory.backend.discovery.quota import QuotaRefused
from factory.backend.discovery.youtube import CHANNEL_ID_RE, VIDEO_ID_RE


MARKER_PATTERN = r"aicf:[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}"


def valid_page_token(token: object) -> bool:
    return isinstance(token, str) and 0 < len(token) <= 1024 and token.isascii() and token.isprintable() and not token.isspace()


@dataclass(frozen=True)
class Attempt:
    account_id: str
    connection_id: str
    publication_id: str
    generation: int
    channel_id: str
    byte_size: int
    uploads_playlist: str | None
    marker: str | None
    description_sha256: str | None = None

    @property
    def has_marker_binding(self) -> bool:
        return (re.fullmatch(MARKER_PATTERN, self.marker or "") is not None
                and re.fullmatch(r"[0-9a-f]{64}", self.description_sha256 or "") is not None)


@dataclass(frozen=True)
class SessionReply:
    status: int
    body: dict[str, Any] | None = None
    received_range: str | None = None
    quota_id: str | None = None
    has_location: bool = False
    retry_after: bool = False


@dataclass(frozen=True)
class PlaylistPage:
    items: list[dict[str, Any]]
    next_token: str | None = None


class RecoveryReader(Protocol):
    """Scope both reads to the stored attempt. None means no saved session; read errors must raise."""
    def session_status(self, attempt: Attempt) -> SessionReply | None: ...
    def uploads_page(self, attempt: Attempt, token: str | None) -> PlaylistPage: ...


@dataclass(frozen=True)
class Evidence:
    state: Literal["REMOTE_VIDEO_FOUND", "SESSION_INCOMPLETE", "UNKNOWN"]
    reason: str
    video_id: str | None = None
    received_bytes: int | None = None
    read_quota_id: str | None = None


def uploaded_video_id(body: Any, channel_id: str) -> str | None:
    if not isinstance(body, dict) or body.get("kind") != "youtube#video":
        return None
    vid, snippet, status = body.get("id"), body.get("snippet"), body.get("status")
    if (isinstance(vid, str) and VIDEO_ID_RE.fullmatch(vid) and isinstance(snippet, dict)
            and snippet.get("channelId") == channel_id and isinstance(status, dict)
            and status.get("uploadStatus") in ("uploaded", "processed")):
        return vid
    return None


def session_received_bytes(received_range: str | None, total: int) -> int | None:
    """Number of contiguous bytes in a 308 response. A complete range needs a final receipt."""
    if total < 1:
        return None
    if received_range is None:
        return 0
    match = re.fullmatch(r"bytes=0-([0-9]{1,20})", received_range)
    if match:
        count = int(match[1]) + 1
        if count < total:
            return count
    return None


def session_evidence(attempt: Attempt, reply: SessionReply) -> Evidence:
    if reply.status == 308:
        if reply.has_location:
            return Evidence("UNKNOWN", "SESSION_REDIRECT")
        count = session_received_bytes(reply.received_range, attempt.byte_size)
        if count is None:
            return Evidence("UNKNOWN", "INVALID_RANGE")
        if reply.retry_after:
            return Evidence("UNKNOWN", "SESSION_RETRY_LATER")
        return Evidence("SESSION_INCOMPLETE", "SESSION_RANGE", received_bytes=count, read_quota_id=reply.quota_id)
    if reply.status in (200, 201):
        vid = uploaded_video_id(reply.body, attempt.channel_id)
        if vid is not None:
            return Evidence("REMOTE_VIDEO_FOUND", "SESSION_VIDEO", video_id=vid, read_quota_id=reply.quota_id)
    return Evidence("UNKNOWN", "SESSION_UNCONFIRMED")


def _matching_video(item: dict, attempt: Attempt) -> str | None:
    snippet = item.get("snippet")
    if not isinstance(snippet, dict) or not isinstance(snippet.get("description"), str):
        raise ValueError("Unreadable uploads item")
    if attempt.marker not in snippet["description"].splitlines():
        return None
    if sha256_hex(snippet["description"]) != attempt.description_sha256:
        raise ValueError("The marked description differs from the operator-confirmed text")
    resource = snippet.get("resourceId")
    content = item.get("contentDetails")
    if (snippet.get("playlistId") != attempt.uploads_playlist or snippet.get("videoOwnerChannelId") != attempt.channel_id
            or not isinstance(resource, dict) or resource.get("kind") != "youtube#video" or not isinstance(content, dict)):
        raise ValueError("Marker has no matching destination")
    vid = resource.get("videoId")
    if not isinstance(vid, str) or not VIDEO_ID_RE.fullmatch(vid) or vid != content.get("videoId"):
        raise ValueError("Marker has conflicting video identity")
    return vid


def reconcile_unknown(attempt: Attempt, reader: RecoveryReader, *, page_budget: int) -> Evidence:
    """Return a read-only observation. No result authorizes retry or asserts public visibility."""
    if (not all((attempt.account_id, attempt.connection_id, attempt.publication_id))
            or not CHANNEL_ID_RE.fullmatch(attempt.channel_id) or attempt.generation < 1 or attempt.byte_size < 1
            or not 0 <= page_budget <= 20):
        raise ValueError("Invalid attempt binding or reconciliation page budget")
    try:
        reply = reader.session_status(attempt)
        if reply is not None and reply.status != 404:
            return session_evidence(attempt, reply)
        if not attempt.uploads_playlist or not attempt.has_marker_binding:
            return Evidence("UNKNOWN", "NO_MARKER_BINDING")
        token = None
        seen_tokens: set[str] = set()
        found: str | None = None
        for _ in range(page_budget):
            page = reader.uploads_page(attempt, token)
            for item in page.items:
                if not isinstance(item, dict):
                    return Evidence("UNKNOWN", "INVALID_PLAYLIST")
                vid = _matching_video(item, attempt)
                if vid:
                    if found is not None:
                        return Evidence("UNKNOWN", "AMBIGUOUS_MARKER")
                    found = vid
            token = page.next_token
            if token is None:
                if found:
                    return Evidence("REMOTE_VIDEO_FOUND", "UPLOADS_MARKER", video_id=found)
                return Evidence("UNKNOWN", "MARKER_NOT_FOUND")
            if not valid_page_token(token) or token in seen_tokens:
                return Evidence("UNKNOWN", "INVALID_PAGINATION")
            seen_tokens.add(token)
        return Evidence("UNKNOWN", "PAGE_BUDGET")
    except QuotaRefused as exc:
        return Evidence("UNKNOWN", exc.code)
    except (OSError, ProviderError):
        return Evidence("UNKNOWN", "READ_UNAVAILABLE")
    except ValueError:
        return Evidence("UNKNOWN", "INVALID_PROVIDER_EVIDENCE")
