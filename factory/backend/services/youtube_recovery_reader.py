"""Read only a previously bound YouTube upload session and its channel's uploads playlist."""
import json
from urllib.parse import parse_qs, urlsplit

import httpx

from factory.backend.discovery.quota import QuotaGuard, QuotaRefused
from factory.backend.discovery.youtube import classify_error, error_reason
from factory.backend.services.youtube_reconciliation import Attempt, PlaylistPage, SessionReply


class YouTubeRecoveryReader:
    """Caller supplies the existing authenticated binding and transport. No credential discovery or send method."""
    def __init__(self, attempt: Attempt, *, session_uri: str | None, access_token: str,
                 transport: httpx.BaseTransport, quota: QuotaGuard):
        if quota.account_id != attempt.account_id or quota.credential not in ("OAUTH", "FIXTURE"):
            raise ValueError("Quota belongs to a different account or credential type")
        if not access_token or any(ord(c) <= 32 or ord(c) > 126 for c in access_token):
            raise ValueError("Missing or invalid recovery authorization")
        if session_uri is not None:
            parts = urlsplit(session_uri)
            if (not session_uri.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in session_uri)
                    or parts.scheme != "https" or parts.netloc != "www.googleapis.com"
                    or parts.path != "/upload/youtube/v3/videos" or parts.fragment
                    or len(parse_qs(parts.query, max_num_fields=32).get("upload_id", [])) != 1):
                raise ValueError("Unrecognized resumable session URI")
        self._bound = attempt
        self._session_uri = session_uri
        self._access = access_token
        self._transport = transport
        self._quota = quota

    def _check(self, attempt: Attempt) -> None:
        if self._bound != attempt or self._quota.account_id != attempt.account_id:
            raise ValueError("Recovery request does not match the original binding")

    def _request(self, method: str, url: str, *, params=None, headers=None) -> tuple[int, str | None, dict | None]:
        request = httpx.Request(method, url, params=params, content=b"",
                                headers={"Authorization": f"Bearer {self._access}", "Accept-Encoding": "identity", **(headers or {})},
                                extensions={"timeout": {"connect": 5.0, "read": 10.0, "write": 10.0, "pool": 5.0}})
        # One transport request. There is no client-level URL logging, redirect handling or recovery retry.
        response = self._transport.handle_request(request)
        try:
            data = bytearray()
            for part in response.iter_bytes():
                if len(data) + len(part) > 1024 * 1024:
                    raise ValueError("Unusable recovery response")
                data.extend(part)
            parsed = None
            if data:
                try:
                    candidate = json.loads(data)
                except (UnicodeError, ValueError):
                    candidate = None
                if isinstance(candidate, dict):
                    parsed = candidate
            return response.status_code, response.headers.get("range"), parsed
        finally:
            response.close()

    def _booked_request(self, operation: str, method: str, url: str, *, accepted: tuple[int, ...],
                        params: dict[str, str] | None = None, headers: dict[str, str] | None = None
                        ) -> tuple[int, str | None, dict | None]:
        if operation not in self._quota.cfg.operations:
            raise QuotaRefused("RECOVERY_QUOTA_UNCONFIGURED", operation, "No verified quota rule for this recovery request.")
        with self._quota.request(operation) as ticket:
            try:
                status, received, body = self._request(method, url, params=params, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                ticket.settle("NOT_SENT")
                raise OSError("YouTube recovery unavailable") from None
            except httpx.HTTPError:
                raise OSError("YouTube recovery unavailable") from None
            if status not in accepted:
                error = classify_error(status, error_reason(body))
                outcome = "QUOTA_EXCEEDED" if error.code == "PROVIDER_QUOTA_EXHAUSTED" else "ERROR"
                ticket.settle(outcome, http_status=status)
                raise error
            if operation == "playlistItems.list" and not (isinstance(body, dict) and isinstance(body.get("items"), list)):
                ticket.settle("ERROR", http_status=status)
                raise ValueError("Invalid uploads playlist")
            ticket.settle("OK", http_status=status)
        return status, received, body

    def session_status(self, attempt: Attempt) -> SessionReply | None:
        self._check(attempt)
        if self._session_uri is None:
            return None
        status, received, body = self._booked_request(
            "resumable.status", "PUT", self._session_uri, accepted=(200, 201, 308, 404),
            headers={"Content-Length": "0", "Content-Range": f"bytes */{attempt.byte_size}"})
        return SessionReply(status, body, received)

    def uploads_page(self, attempt: Attempt, token: str | None) -> PlaylistPage:
        self._check(attempt)
        if not attempt.uploads_playlist:
            raise ValueError("Missing bound uploads playlist")
        params = {"part": "snippet,contentDetails", "playlistId": attempt.uploads_playlist, "maxResults": "50"}
        if token is not None:
            params["pageToken"] = token
        _, _, body = self._booked_request("playlistItems.list", "GET", "https://www.googleapis.com/youtube/v3/playlistItems",
                                          accepted=(200,), params=params)
        assert body is not None  # _booked_request checked the page before settling the ticket
        return PlaylistPage(body["items"], body.get("nextPageToken"))
