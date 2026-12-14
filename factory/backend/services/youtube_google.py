"""Read-only YouTube identity for a Google desktop client. Only the browser receives the consent URL."""

import base64
import hashlib
import hmac
import json
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from factory.backend.core.ids import hash_payload
from factory.backend.discovery.quota import QuotaGuard
from factory.backend.discovery.youtube import CHANNEL_ID_RE, PLAYLIST_ID_RE, classify_error, error_reason
from factory.backend.services.youtube_reconciliation import valid_page_token

SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
CONSENT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
CHANNELS = "https://www.googleapis.com/youtube/v3/channels"
VIDEOS = "https://www.googleapis.com/youtube/v3/videos"
OWNED_PLAYLIST_IDENTITY_PAGES = 4


class VerificationError(Exception):
    """Only this local code may be shown to the user."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def desktop_consent(client_id: str, verifier: str, *, opener=webbrowser.open, timeout=120) -> tuple[str, str]:
    return _desktop_consent(client_id, verifier, scope=SCOPE, access_type="offline", opener=opener, timeout=timeout)


def _desktop_consent(client_id: str, verifier: str, *, scope: str, access_type: str, opener, timeout) -> tuple[str, str]:
    state = secrets.token_urlsafe(32)
    result: dict[str, str] = {}
    deadline = time.monotonic() + timeout

    class Callback(BaseHTTPRequestHandler):
        timeout = 2

        def log_message(self, *args):
            pass  # An HTTP access log would contain the authorization code.

        def do_GET(self):
            parts = urlsplit(self.path)
            query = parse_qs(parts.query, max_num_fields=32)
            states = query.get("state", [])
            valid = (self.headers.get("Host") == host and parts.path == "/callback"
                     and len(states) == 1 and hmac.compare_digest(states[0].encode(), state.encode())
                     and time.monotonic() < deadline)
            if valid:
                if query.get("error") == ["access_denied"]:
                    result["error"] = "CANCELLED"
                elif "error" in query or len(query.get("code", [])) != 1:
                    result["error"] = "GOOGLE_UNAVAILABLE"
                else:
                    result["code"] = query["code"][0]
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Return to AI Content Factory." if valid else b"Invalid authorization attempt.")

    class QuietLoopback(HTTPServer):
        allow_reuse_address = False

        def handle_error(self, request, client_address):
            pass  # Incomplete local requests must not leak callback data.

    with QuietLoopback(("127.0.0.1", 0), Callback) as listener:
        host = f"127.0.0.1:{listener.server_port}"
        redirect = f"http://{host}/callback"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        url = CONSENT + "?" + urlencode(dict(client_id=client_id, redirect_uri=redirect, response_type="code",
                                            scope=scope, access_type=access_type, prompt="consent", state=state,
                                            code_challenge=challenge, code_challenge_method="S256"))
        if not opener(url):
            raise VerificationError("BROWSER_UNAVAILABLE")
        while not result:
            listener.timeout = deadline - time.monotonic()
            if listener.timeout <= 0:
                raise VerificationError("ATTEMPT_EXPIRED")
            listener.handle_request()
    if "error" in result:
        raise VerificationError(result["error"])
    return result["code"], redirect


class GoogleReadOnly:
    def __init__(self, client_id: str, client_secret: str | None, http: httpx.Client, consent=desktop_consent,
                 *, video_transport: httpx.BaseTransport | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.http = http
        self.consent = consent
        self.video_transport = video_transport

    def tokens(self, refresh: str | None) -> tuple[str, str]:
        if refresh:
            form = {"grant_type": "refresh_token", "refresh_token": refresh}
        else:
            verifier = secrets.token_urlsafe(48)
            code, redirect = self.consent(self.client_id, verifier)
            form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                    "code_verifier": verifier}
        form["client_id"] = self.client_id
        if self.client_secret:
            form["client_secret"] = self.client_secret
        response = self.http.post(TOKEN, data=form)
        if response.status_code in (400, 401):
            problem = response.json().get("error")
            if problem == "invalid_grant":
                raise VerificationError("REAUTH_REQUIRED")
            if problem in {"invalid_client", "unauthorized_client"}:
                raise VerificationError("CLIENT_NOT_CONFIGURED")
        response.raise_for_status()
        data = response.json()
        # The initial grant must prove its scope. A refresh can omit an unchanged scope (RFC 6749).
        scopes = data.get("scope", SCOPE if refresh else "")
        if not isinstance(scopes, str) or scopes.split() != [SCOPE]:
            raise VerificationError("SCOPE_MISMATCH")
        access, renewed = data.get("access_token"), data.get("refresh_token", refresh)
        if (data.get("token_type", "").lower() != "bearer" or not isinstance(access, str) or not access
                or not isinstance(renewed, str) or not renewed):
            raise VerificationError("GOOGLE_UNAVAILABLE")
        return access, renewed

    def owns(self, access: str, channel: str, quota: QuotaGuard) -> bool:
        params = {"part": "id", "mine": "true", "maxResults": "50"}
        seen = set()
        for _ in range(20):
            with quota.request("channels.list") as ticket:
                try:
                    response = self.http.get(CHANNELS, params=params, headers={"Authorization": f"Bearer {access}"})
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                    ticket.settle("NOT_SENT")
                    raise
                ticket.settle("ERROR", http_status=response.status_code)
                if response.status_code == 401:
                    raise VerificationError("REAUTH_REQUIRED")
                if response.status_code == 403:
                    reason = error_reason(response.json())
                    if classify_error(403, reason).code == "PROVIDER_QUOTA_EXHAUSTED":
                        ticket.settle("QUOTA_EXCEEDED", http_status=403)
                        raise VerificationError("CHANNEL_QUOTA_EXHAUSTED")
                response.raise_for_status()
                data = response.json()
                ticket.settle("OK", http_status=response.status_code)
            if any(item["id"] == channel for item in data["items"]):
                return True
            page = data.get("nextPageToken")
            if not page:
                return False
            if page in seen:
                break
            seen.add(page)
            params["pageToken"] = page
        raise VerificationError("GOOGLE_UNAVAILABLE")

    def _items_page(self, access: str, url: str, params: dict, quota: QuotaGuard, operation: str) -> dict:
        if self.video_transport is None:
            raise VerificationError("GOOGLE_UNAVAILABLE")
        # These URLs can contain unlisted video IDs or private pagination tokens.
        request = httpx.Request("GET", url, params=params,
                                headers={"Authorization": f"Bearer {access}", "Accept-Encoding": "identity"},
                                extensions={"timeout": self.http.timeout.as_dict()})
        with quota.request(operation) as ticket:
            try:
                response = self.video_transport.handle_request(request)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                ticket.settle("NOT_SENT")
                raise
            status = response.status_code
            ticket.settle("ERROR", http_status=status)
            try:
                if status == 401:
                    raise VerificationError("REAUTH_REQUIRED")
                if status not in (200, 403):
                    raise VerificationError("GOOGLE_UNAVAILABLE")
                payload = bytearray()
                for chunk in response.iter_bytes():
                    if len(payload) + len(chunk) > 65536:
                        raise VerificationError("GOOGLE_UNAVAILABLE")
                    payload.extend(chunk)
                data = json.loads(payload)
            finally:
                response.close()
            if status == 403:
                if classify_error(403, error_reason(data)).code == "PROVIDER_QUOTA_EXHAUSTED":
                    ticket.settle("QUOTA_EXCEEDED", http_status=403)
                    raise VerificationError("CHANNEL_QUOTA_EXHAUSTED")
                raise VerificationError("GOOGLE_UNAVAILABLE")
            if not isinstance(data, dict) or not isinstance(data.get("items"), list):
                raise VerificationError("GOOGLE_UNAVAILABLE")
            ticket.settle("OK", http_status=status)
        return data

    def owned_uploads_playlist(self, access: str, channel_id: str, quota: QuotaGuard) -> str:
        """Read up to four pages of the credential's own channels; accept one exact, unambiguous binding."""
        params = {"part": "id,contentDetails", "mine": "true", "maxResults": "50",
                  "fields": "nextPageToken,items(kind,id,contentDetails/relatedPlaylists/uploads)"}
        seen_pages: set[str] = set()
        seen_channels: set[str] = set()
        uploads = None
        for _ in range(OWNED_PLAYLIST_IDENTITY_PAGES):
            page = self._items_page(access, CHANNELS, params, quota, "channels.list")
            if len(page["items"]) > 50:
                raise VerificationError("INVALID_CHANNEL_EVIDENCE")
            for item in page["items"]:
                if not isinstance(item, dict) or item.get("kind") != "youtube#channel":
                    raise VerificationError("INVALID_CHANNEL_EVIDENCE")
                identity = item.get("id")
                if not isinstance(identity, str) or not CHANNEL_ID_RE.fullmatch(identity) or identity in seen_channels:
                    raise VerificationError("INVALID_CHANNEL_EVIDENCE")
                seen_channels.add(identity)
                if identity == channel_id:
                    details = item.get("contentDetails")
                    related = details.get("relatedPlaylists") if isinstance(details, dict) else None
                    uploads = related.get("uploads") if isinstance(related, dict) else None
                    if not isinstance(uploads, str) or not PLAYLIST_ID_RE.fullmatch(uploads):
                        raise VerificationError("UPLOADS_PLAYLIST_UNVERIFIED")
            if "nextPageToken" not in page:
                if uploads is None:
                    raise VerificationError("CHANNEL_MISMATCH")
                return uploads
            token = page["nextPageToken"]
            if not valid_page_token(token) or token in seen_pages:
                raise VerificationError("INVALID_CHANNEL_EVIDENCE")
            seen_pages.add(token)
            params["pageToken"] = token
        raise VerificationError("CHANNEL_PAGE_BUDGET")

    def video_visibility(self, access: str, video_id: str, channel_id: str, quota: QuotaGuard, *,
                         snippet_digest: str | None = None) -> dict:
        params = {"part": "snippet,status", "id": video_id,
                  "fields": "nextPageToken,items(kind,id,snippet/channelId,status(privacyStatus,uploadStatus))"}
        if snippet_digest:
            params["fields"] = ("nextPageToken,items(kind,id,snippet(channelId,title,description),"
                                "status(privacyStatus,uploadStatus,publishAt))")
        data = self._items_page(access, VIDEOS, params, quota, "videos.list")
        unknown = {"state": "UNKNOWN", "privacy": None, "upload_status": None}
        if len(data["items"]) != 1 or data.get("nextPageToken"):
            return unknown
        video = data["items"][0]
        if (not isinstance(video, dict) or video.get("kind") != "youtube#video" or video.get("id") != video_id
                or not isinstance(video.get("snippet"), dict) or video["snippet"].get("channelId") != channel_id
                or not isinstance(video.get("status"), dict)):
            return unknown
        privacy = video["status"].get("privacyStatus")
        upload = video["status"].get("uploadStatus")
        if privacy not in ("private", "unlisted", "public") or upload not in ("uploaded", "processed", "failed", "rejected", "deleted"):
            return unknown
        result = {"state": "OBSERVED", "privacy": privacy, "upload_status": upload}
        if snippet_digest:
            snippet = {k: video["snippet"].get(k) for k in ("title", "description")}
            if privacy != "private":
                result["private_check"] = "NOT_PRIVATE"
            elif "publishAt" in video["status"]:
                result["private_check"] = "SCHEDULED"
            elif upload != "processed" or not all(isinstance(v, str) for v in snippet.values()):
                result["private_check"] = "UNCONFIRMED"
            elif hash_payload(snippet) != snippet_digest:
                result["private_check"] = "METADATA_CHANGED"
            else:
                result["private_check"] = "MATCHED"
        return result
