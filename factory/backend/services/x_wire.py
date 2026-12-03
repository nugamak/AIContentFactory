"""One-shot X API v2 transport for the operator's native-app publication pilot."""

import base64
import hashlib
import json
import re
import secrets
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import httpx

_API = "https://api.x.com"
_CONSENT = "https://x.com/i/oauth2/authorize"
_SCOPES = ("tweet.read", "tweet.write", "users.read", "media.write")
_RESPONSE_LIMIT = 64 * 1024
_MAX_CHUNK = 4 * 1024 * 1024


class XWireError(Exception):
    """Only stable local codes and optional HTTP status cross the operator boundary."""

    def __init__(self, code: str, status: int | None = None):
        self.code = code
        self.status = status
        super().__init__(code)


@dataclass(frozen=True)
class Processing:
    state: str
    check_after_secs: int = 0


def _xid(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        raise XWireError("X_INVALID_ID")
    return value


def _token(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,8192}", value):
        raise XWireError("X_INVALID_TOKEN")
    return value


def _unique_fields(pairs: list[tuple]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise XWireError("X_INVALID_RESPONSE")
    return fields


def _send(transport: httpx.BaseTransport, request: httpx.Request, expected: int) -> dict:
    # A transport has no redirect, cookie, auth or retry middleware and does not log callback data.
    request.headers["Accept-Encoding"] = "identity"
    request.headers["Accept"] = "application/json"
    request.extensions["timeout"] = httpx.Timeout(30.0, connect=10.0).as_dict()
    try:
        response = transport.handle_request(request)
        try:
            if response.status_code != expected:
                raise XWireError("X_HTTP_STATUS", response.status_code)
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise XWireError("X_INVALID_RESPONSE")
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > _RESPONSE_LIMIT:
                    raise XWireError("X_INVALID_RESPONSE")
                body.extend(chunk)
        finally:
            response.close()
        payload = json.loads(body, object_pairs_hook=_unique_fields)
    except (httpx.HTTPError, OSError):
        raise XWireError("X_TRANSPORT_UNCERTAIN") from None
    except (ValueError, RecursionError):
        raise XWireError("X_INVALID_RESPONSE") from None
    if not isinstance(payload, dict) or "error" in payload or payload.get("errors", []) != []:
        raise XWireError("X_INVALID_RESPONSE")
    return payload


class XClient:
    def __init__(self, access_token: str, transport: httpx.BaseTransport | None = None):
        token = _token(access_token)
        self._auth = {"Authorization": "Bearer " + token}
        self._transport = transport if transport is not None else httpx.HTTPTransport(trust_env=False, retries=0)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self._auth.clear()
        self._transport.close()

    def _data(self, method: str, path: str, expected: int = 200, **kwargs) -> dict:
        request = httpx.Request(method, _API + path, headers=self._auth, **kwargs)
        data = _send(self._transport, request, expected).get("data")
        if not isinstance(data, dict):
            raise XWireError("X_INVALID_RESPONSE")
        return data

    def me(self) -> str:
        return _xid(self._data("GET", "/2/users/me").get("id"))

    def initialize(self, size: int) -> str:
        if type(size) is not int or size <= 0:
            raise XWireError("X_INVALID_SIZE")
        data = self._data("POST", "/2/media/upload/initialize", json={
            "media_type": "video/mp4", "media_category": "tweet_video", "total_bytes": size,
        })
        return _xid(data.get("id"))

    def append(self, media_id: str, index: int, data: bytes) -> None:
        media_id = _xid(media_id)
        if type(index) is not int or not 0 <= index <= 9999:
            raise XWireError("X_INVALID_SEGMENT")
        if not isinstance(data, bytes) or not 0 < len(data) <= _MAX_CHUNK:
            raise XWireError("X_INVALID_CHUNK")
        self._data("POST", f"/2/media/upload/{media_id}/append",
                   data={"segment_index": str(index)}, files={"media": ("chunk.mp4", data, "video/mp4")})

    @staticmethod
    def _processing(data: dict, media_id: str, *, finalized: bool) -> Processing:
        if _xid(data.get("id")) != media_id:
            raise XWireError("X_MEDIA_ID_MISMATCH")
        if finalized and "processing_info" not in data:
            return Processing("succeeded")
        info = data.get("processing_info")
        if not isinstance(info, dict) or info.get("state") not in ("pending", "in_progress", "succeeded", "failed"):
            raise XWireError("X_INVALID_PROCESSING")
        state = info["state"]
        if state != "failed" and info.get("error") is not None:
            raise XWireError("X_INVALID_PROCESSING")
        delay = info.get("check_after_secs", 1 if state in ("pending", "in_progress") else 0)
        if type(delay) is not int or not 0 <= delay <= 2**31 - 1:
            raise XWireError("X_INVALID_PROCESSING")
        return Processing(state, delay)

    def finalize(self, media_id: str) -> Processing:
        media_id = _xid(media_id)
        data = self._data("POST", f"/2/media/upload/{media_id}/finalize")
        return self._processing(data, media_id, finalized=True)

    def status(self, media_id: str) -> Processing:
        media_id = _xid(media_id)
        data = self._data("GET", "/2/media/upload", params={"command": "STATUS", "media_id": media_id})
        return self._processing(data, media_id, finalized=False)

    def create_post(self, text: str, media_id: str, *, reply_settings: str | None = None) -> str:
        if not isinstance(text, str):
            raise XWireError("X_INVALID_TEXT")
        payload = {"text": text, "media": {"media_ids": [_xid(media_id)]}}
        if reply_settings is not None:
            if reply_settings not in ("following", "mentionedUsers"):
                raise XWireError("X_INVALID_REPLY_SETTINGS")
            payload["reply_settings"] = reply_settings
        data = self._data("POST", "/2/tweets", 201, json=payload)
        return _xid(data.get("id"))


def _loopback_code(client_id: str, redirect_uri: str, challenge: str, opener: Callable, timeout: float) -> str:
    # Require the exact pre-registered loopback URL. X native clients cannot use arbitrary ephemeral redirects.
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})(/[A-Za-z0-9/_-]+)", redirect_uri)
    if not match or not 1024 <= int(match[1]) <= 65535:
        raise XWireError("X_INVALID_REDIRECT")
    host, path = urlsplit(redirect_uri).netloc, match[2]
    state = secrets.token_urlsafe(32)
    result: dict[str, str] = {}
    deadline = time.monotonic() + timeout

    class Callback(BaseHTTPRequestHandler):
        timeout = 2

        def log_message(self, *args):
            pass  # An HTTP access log would contain the authorization code.

        def do_GET(self):
            target = urlsplit(self.path)
            query = parse_qs(target.query, keep_blank_values=True, max_num_fields=12)
            states = query.get("state", [])
            valid = (self.headers.get_all("Host") == [host] and target.path == path and not target.netloc
                     and len(states) == 1 and secrets.compare_digest(states[0].encode(), state.encode())
                     and time.monotonic() < deadline)
            if valid:
                codes = query.get("code", [])
                if "error" in query or len(codes) != 1 or not 0 < len(codes[0]) <= 4096:
                    result["error"] = "X_CONSENT_DENIED"
                else:
                    result["code"] = codes[0]
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Return to AI Content Factory." if valid else b"Invalid callback.")

    class Listener(HTTPServer):
        allow_reuse_address = False

        def handle_error(self, request, client_address):
            pass  # Never print a callback URL, code or state.

    params = dict(response_type="code", client_id=client_id, redirect_uri=redirect_uri, scope=" ".join(_SCOPES),
                  state=state, code_challenge=challenge, code_challenge_method="S256")
    try:
        with Listener(("127.0.0.1", int(match[1])), Callback) as listener:
            if not opener(_CONSENT + "?" + urlencode(params, quote_via=quote)):
                raise XWireError("X_BROWSER_UNAVAILABLE")
            while not result:
                listener.timeout = deadline - time.monotonic()
                if listener.timeout <= 0:
                    raise XWireError("X_CONSENT_EXPIRED")
                listener.handle_request()
    except OSError:
        raise XWireError("X_LOOPBACK_UNAVAILABLE") from None
    if "error" in result:
        raise XWireError(result["error"])
    return result["code"]


def obtain_token(client_id: str, redirect_uri: str, *, opener: Callable = webbrowser.open, timeout: float = 120,
                 transport: httpx.BaseTransport | None = None) -> str:
    """Request one ephemeral native-app grant from X only on explicit operator invocation."""
    if not re.fullmatch(r"[A-Za-z0-9._~-]{1,512}", client_id) or not 0 < timeout <= 300:
        raise XWireError("X_INVALID_OAUTH_CONFIG")
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    code = _loopback_code(client_id, redirect_uri, challenge, opener, timeout)
    request = httpx.Request("POST", _API + "/2/oauth2/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": client_id,
        "redirect_uri": redirect_uri, "code_verifier": verifier,
    })
    http = transport if transport is not None else httpx.HTTPTransport(trust_env=False, retries=0)
    with http:
        data = _send(http, request, 200)
    scopes, kind = data.get("scope"), data.get("token_type")
    if not isinstance(scopes, str) or set(scopes.split()) != set(_SCOPES) or "refresh_token" in data:
        raise XWireError("X_SCOPE_MISMATCH")
    if not isinstance(kind, str) or kind.lower() != "bearer":
        raise XWireError("X_INVALID_TOKEN")
    return _token(data.get("access_token"))
