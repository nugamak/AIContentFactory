"""Read-only YouTube identity for a Google desktop client. Only the browser receives the consent URL."""

import base64
import hashlib
import hmac
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from factory.backend.discovery.quota import QuotaGuard
from factory.backend.discovery.youtube import classify_error, error_reason

SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
CONSENT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
CHANNELS = "https://www.googleapis.com/youtube/v3/channels"


class VerificationError(Exception):
    """Only this local code may be shown to the user."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def desktop_consent(client_id: str, verifier: str, *, opener=webbrowser.open, timeout=120) -> tuple[str, str]:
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
                                            scope=SCOPE, access_type="offline", prompt="consent", state=state,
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
    def __init__(self, client_id: str, client_secret: str | None, http: httpx.Client, consent=desktop_consent):
        self.client_id = client_id
        self.client_secret = client_secret
        self.http = http
        self.consent = consent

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
