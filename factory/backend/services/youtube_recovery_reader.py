"""Read only a previously bound YouTube upload session and its channel's uploads playlist."""
import json
from urllib.parse import parse_qs, urlsplit

import httpx

from factory.backend.core.ids import sha256_hex
from factory.backend.discovery.provider import ProviderError
from factory.backend.discovery.quota import QuotaGuard, QuotaRefused
from factory.backend.discovery.youtube import VIDEO_ID_RE, classify_error, error_reason
from factory.backend.services.youtube_reconciliation import (
    Attempt, Evidence, PlaylistPage, SessionReply, session_evidence, uploaded_video_id, valid_page_token,
)


def validate_session_uri(uri: str) -> str:
    """Return the original, byte-preserved address of one supported YouTube upload session."""
    if not isinstance(uri, str) or not uri.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in uri):
        raise ValueError("Unrecognized resumable session URI")
    try:
        parts = urlsplit(uri)
        ids = parse_qs(parts.query, keep_blank_values=True, max_num_fields=32).get("upload_id", [])
    except ValueError:
        raise ValueError("Unrecognized resumable session URI") from None
    if (parts.scheme != "https" or parts.netloc != "www.googleapis.com" or parts.path != "/upload/youtube/v3/videos"
            or "#" in uri or len(ids) != 1 or not ids[0]):
        raise ValueError("Unrecognized resumable session URI")
    return uri


class YouTubeRecoveryReader:
    """Caller supplies the existing authenticated binding and transport. No credential discovery or send method."""
    def __init__(self, attempt: Attempt, *, session_uri: str | None, access_token: str,
                 transport: httpx.BaseTransport, quota: QuotaGuard):
        if quota.account_id != attempt.account_id or quota.credential not in ("OAUTH", "FIXTURE"):
            raise ValueError("Quota belongs to a different account or credential type")
        if not access_token or any(ord(c) <= 32 or ord(c) > 126 for c in access_token):
            raise ValueError("Missing or invalid recovery authorization")
        self._bound = attempt
        self._session_uri = validate_session_uri(session_uri) if session_uri is not None else None
        self._access = access_token
        self._transport = transport
        self._quota = quota

    def _check(self, attempt: Attempt) -> None:
        if self._bound != attempt or self._quota.account_id != attempt.account_id:
            raise ValueError("Recovery request does not match the original binding")

    def _request(self, method: str, url: str, *, params=None, headers=None) -> httpx.Response:
        request = httpx.Request(method, url, params=params, content=b"",
                                headers={"Authorization": f"Bearer {self._access}", "Accept-Encoding": "identity", **(headers or {})},
                                extensions={"timeout": {"connect": 5.0, "read": 10.0, "write": 10.0, "pool": 5.0}})
        # One transport request. There is no client-level URL logging, redirect handling or recovery retry.
        return self._transport.handle_request(request)

    @staticmethod
    def _read_body(response: httpx.Response) -> dict | None:
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Unsupported recovery response encoding")
        data = bytearray()
        for part in response.iter_bytes(chunk_size=64 * 1024):
            if len(data) + len(part) > 1024 * 1024:
                raise ValueError("Unusable recovery response")
            data.extend(part)
        try:
            parsed = json.loads(data) if data else None
        except (UnicodeError, ValueError, RecursionError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _booked_request(self, operation: str, method: str, url: str, *, accepted: tuple[int, ...],
                        params: dict[str, str] | None = None, headers: dict[str, str] | None = None
                        ) -> tuple[int, httpx.Headers, dict | None, str]:
        if operation not in self._quota.cfg.operations:
            raise QuotaRefused("RECOVERY_QUOTA_UNCONFIGURED", operation, "No verified quota rule for this recovery request.")
        with self._quota.request(operation) as ticket:
            try:
                response = self._request(method, url, params=params, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                ticket.settle("NOT_SENT")
                raise OSError("YouTube recovery unavailable") from None
            except httpx.HTTPError:
                raise OSError("YouTube recovery unavailable") from None
            status, response_headers = response.status_code, response.headers
            # Headers arrived: a read/decoder failure still consumed the configured charge.
            ticket.settle("ERROR", http_status=status)
            try:
                body = self._read_body(response)
            except httpx.HTTPError:
                raise OSError("YouTube recovery unavailable") from None
            finally:
                response.close()
            if status not in accepted:
                error = classify_error(status, error_reason(body))
                outcome = "QUOTA_EXCEEDED" if error.code == "PROVIDER_QUOTA_EXHAUSTED" else "ERROR"
                ticket.settle(outcome, http_status=status)
                raise error
            if operation in ("playlistItems.list", "videos.list") and not (
                    isinstance(body, dict) and isinstance(body.get("items"), list)):
                ticket.settle("ERROR", http_status=status)
                raise ValueError("Invalid resource list")
            if operation == "playlistItems.list" and (
                    len(body["items"]) > 50 or ("nextPageToken" in body and not valid_page_token(body["nextPageToken"]))):
                ticket.settle("ERROR", http_status=status)
                raise ValueError("Invalid uploads page")
            outcome, reason = "OK", None
            if operation == "resumable.status" and status != 404:
                reply = self._session_reply(status, response_headers, body, ticket.id)
                observed = session_evidence(self._bound, reply)
                if observed.state == "UNKNOWN" and observed.reason != "SESSION_RETRY_LATER":
                    outcome, reason = "ERROR", observed.reason
            ticket.settle(outcome, http_status=status, reason=reason)
        return status, response_headers, body, ticket.id

    @staticmethod
    def _session_reply(status: int, headers: httpx.Headers, body: dict | None, quota_id: str) -> SessionReply:
        return SessionReply(status, body, headers.get("range"), quota_id,
                            has_location="location" in headers, retry_after="retry-after" in headers)

    def session_status(self, attempt: Attempt) -> SessionReply | None:
        self._check(attempt)
        if self._session_uri is None:
            return None
        status, headers, body, quota_id = self._booked_request(
            "resumable.status", "PUT", self._session_uri, accepted=(200, 201, 308, 404),
            headers={"Content-Length": "0", "Content-Range": f"bytes */{attempt.byte_size}"})
        return self._session_reply(status, headers, body, quota_id)

    def uploads_page(self, attempt: Attempt, token: str | None) -> PlaylistPage:
        self._check(attempt)
        if not attempt.uploads_playlist:
            raise ValueError("Missing bound uploads playlist")
        params = {"part": "snippet,contentDetails", "playlistId": attempt.uploads_playlist, "maxResults": "50"}
        if token is not None:
            params["pageToken"] = token
        _, _, body, _ = self._booked_request(
            "playlistItems.list", "GET", "https://www.googleapis.com/youtube/v3/playlistItems", accepted=(200,), params=params)
        assert body is not None  # _booked_request checked the page before settling the ticket
        return PlaylistPage(body["items"], body.get("nextPageToken"))

    def verify_marked_video(self, attempt: Attempt, video_id: str) -> Evidence:
        """Confirm the underlying video after the playlist has yielded one unique candidate."""
        self._check(attempt)
        if (not attempt.uploads_playlist or not attempt.has_marker_binding
                or not isinstance(video_id, str) or not VIDEO_ID_RE.fullmatch(video_id)):
            return Evidence("UNKNOWN", "NO_MARKER_BINDING")
        try:
            _, _, body, ticket = self._booked_request(
                "videos.list", "GET", "https://www.googleapis.com/youtube/v3/videos", accepted=(200,),
                params={"id": video_id, "part": "snippet,status",
                        "fields": "nextPageToken,items(kind,id,snippet(channelId,description),status/uploadStatus)"})
            if body is not None and len(body["items"]) == 1 and "nextPageToken" not in body:
                video = body["items"][0]
                if uploaded_video_id(video, attempt.channel_id) == video_id:
                    description = video["snippet"].get("description")
                    if (isinstance(description, str) and attempt.marker in description.splitlines()
                            and sha256_hex(description) == attempt.description_sha256):
                        return Evidence("REMOTE_VIDEO_FOUND", "UPLOADS_MARKER", video_id=video_id, read_quota_id=ticket)
            return Evidence("UNKNOWN", "VIDEO_UNCONFIRMED")
        except QuotaRefused as exc:
            return Evidence("UNKNOWN", exc.code)
        except (OSError, ProviderError):
            return Evidence("UNKNOWN", "READ_UNAVAILABLE")
        except ValueError:
            return Evidence("UNKNOWN", "INVALID_PROVIDER_EVIDENCE")
