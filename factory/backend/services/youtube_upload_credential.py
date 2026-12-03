"""Bind one short-lived Google grant to the only uploading channel of a verified access token."""
import json
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from sqlalchemy import Engine

from factory.backend.discovery.config import YouTubeConfig
from factory.backend.discovery.quota import QuotaGuard, Ticket, bucket_status
from factory.backend.discovery.youtube import classify_error, error_reason
from factory.backend.services import audit, publications
from factory.backend.services.publication_attempts import UPLOAD_SCOPE, UploadGrant
from factory.backend.services.youtube_google import CHANNELS, SCOPE, TOKEN, VerificationError, _desktop_consent


_REQUIRED = frozenset((SCOPE, UPLOAD_SCOPE))
_TIMEOUT = {"connect": 5.0, "read": 10.0, "write": 10.0, "pool": 5.0}


@dataclass(frozen=True)
class VerifiedUploadCredential:
    grant: UploadGrant
    access_token: str = field(repr=False)
    expires_at: float = field(repr=False)

    def require_current(self) -> None:
        if time.monotonic() >= self.expires_at:
            raise VerificationError("REAUTH_REQUIRED")


def upload_desktop_consent(client_id: str, verifier: str, *, opener, timeout=120) -> tuple[str, str]:
    """Explicit PKCE loopback consent. Do not request a persistent refresh credential."""
    return _desktop_consent(client_id, verifier, scope=" ".join(sorted(_REQUIRED)), access_type="online",
                            opener=opener, timeout=timeout)


def _response(transport: httpx.BaseTransport, request: httpx.Request, *, ticket: Ticket | None = None) -> tuple[int, dict]:
    try:
        response = transport.handle_request(request)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        if ticket is not None:
            ticket.settle("NOT_SENT")
        raise VerificationError("GOOGLE_UNAVAILABLE") from None
    try:
        if ticket is not None:
            # Headers prove the request was sent, even if reading or closing the body fails.
            ticket.settle("ERROR", http_status=response.status_code)
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise VerificationError("GOOGLE_UNAVAILABLE")
        body = bytearray()
        for block in response.iter_bytes(chunk_size=16384):
            if len(body) + len(block) > 65536:
                raise VerificationError("GOOGLE_UNAVAILABLE")
            body.extend(block)
        try:
            value = json.loads(body)
        except (ValueError, RecursionError):
            value = None
        if not isinstance(value, dict):
            raise VerificationError("GOOGLE_UNAVAILABLE")
        return response.status_code, value
    finally:
        response.close()


def bind_upload_credential(engine: Engine, account_id: str, connection_id: str, *, client_id: str,
                           transport: httpx.BaseTransport, consent: Callable[[str, str], tuple[str, str]],
                           quota_config: YouTubeConfig, actor: str, client_secret: str | None = None) -> VerifiedUploadCredential:
    """Fresh code exchange and one quota-booked identity lookup. Takes no token, channel ID, job or refresh grant."""
    audit.check_person(actor)
    if not client_id:
        raise VerificationError("CLIENT_NOT_CONFIGURED")
    if not {"channels.list", "videos.insert", "resumable.status", "resumable.chunk"} <= quota_config.operations.keys():
        raise VerificationError("RECOVERY_QUOTA_UNCONFIGURED")
    quota = QuotaGuard(engine, quota_config, "OAUTH", account_id=account_id)
    lookup = quota_config.operations["channels.list"]
    with engine.connect() as conn:
        target = publications._selected_channel(conn, account_id, connection_id)
        remaining = bucket_status(conn, quota_config, quota.clock())["buckets"][lookup.bucket]
        if remaining["provider_exhausted"] or remaining["left"] < lookup.units:
            raise VerificationError("CHANNEL_QUOTA_EXHAUSTED")
    verifier = secrets.token_urlsafe(48)
    try:
        code, redirect = consent(client_id, verifier)
        parsed = urlsplit(redirect)
        port = parsed.port
    except VerificationError:
        raise
    except Exception:
        raise VerificationError("INVALID_AUTHORIZATION_RESPONSE") from None
    if (not isinstance(code, str) or not code or parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not port
            or parsed.netloc != f"127.0.0.1:{port}" or parsed.path != "/callback" or parsed.query or parsed.fragment):
        raise VerificationError("INVALID_AUTHORIZATION_RESPONSE")
    form = {"grant_type": "authorization_code", "client_id": client_id, "code": code, "code_verifier": verifier,
            "redirect_uri": redirect}
    if client_secret:
        form["client_secret"] = client_secret
    started = time.monotonic()
    try:
        status, token = _response(transport, httpx.Request("POST", TOKEN, data=form,
                    headers={"Accept-Encoding": "identity"}, extensions={"timeout": _TIMEOUT}))
    except VerificationError:
        raise
    except Exception:
        raise VerificationError("GOOGLE_UNAVAILABLE") from None
    if status != 200:
        raise VerificationError("REAUTH_REQUIRED" if token.get("error") == "invalid_grant" else "GOOGLE_UNAVAILABLE")
    scopes = token.get("scope")
    if (not isinstance(scopes, str) or len(scopes.split()) != len(_REQUIRED)
            or frozenset(scopes.split()) != _REQUIRED):
        raise VerificationError("SCOPE_MISMATCH")
    access, lifetime = token.get("access_token"), token.get("expires_in")
    if (not isinstance(token.get("token_type"), str) or token["token_type"].lower() != "bearer"
            or not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", access)
            or type(lifetime) is not int or not 0 < lifetime <= 86400):
        raise VerificationError("INVALID_AUTHORIZATION_RESPONSE")

    with engine.connect() as conn:
        if publications._selected_channel(conn, account_id, connection_id) != target:
            raise VerificationError("CHANNEL_SELECTION_CHANGED")
    with quota.request("channels.list") as ticket:
        try:
            status, page = _response(transport, httpx.Request("GET", CHANNELS,
                params={"part": "id", "mine": "true", "maxResults": "50",
                        "fields": "nextPageToken,pageInfo/totalResults,items(kind,id)"},
                headers={"Authorization": "Bearer " + access, "Accept-Encoding": "identity"},
                extensions={"timeout": _TIMEOUT}), ticket=ticket)
        except VerificationError:
            raise
        except Exception:
            raise VerificationError("GOOGLE_UNAVAILABLE") from None
        if status == 403 and classify_error(status, error_reason(page)).code == "PROVIDER_QUOTA_EXHAUSTED":
            ticket.settle("QUOTA_EXCEEDED", http_status=status)
            raise VerificationError("CHANNEL_QUOTA_EXHAUSTED")
        if status != 200:
            raise VerificationError("REAUTH_REQUIRED" if status == 401 else "GOOGLE_UNAVAILABLE")
        items = page.get("items")
        if (not isinstance(items, list) or len(items) != 1 or "nextPageToken" in page
                or not isinstance(items[0], dict) or items[0].get("kind") != "youtube#channel"
                or items[0].get("id") != target
                or ("pageInfo" in page and (not isinstance(page["pageInfo"], dict)
                    or type(page["pageInfo"].get("totalResults")) is not int or page["pageInfo"]["totalResults"] != 1))):
            raise VerificationError("CHANNEL_IDENTITY_UNCONFIRMED")
        ticket.settle("OK", http_status=status)
    with engine.connect() as conn:
        if publications._selected_channel(conn, account_id, connection_id) != target:
            raise VerificationError("CHANNEL_SELECTION_CHANGED")
    bound = VerifiedUploadCredential(UploadGrant(account_id, connection_id, target, _REQUIRED, "OAUTH"),
                                     access, started + lifetime)
    bound.require_current()
    return bound
