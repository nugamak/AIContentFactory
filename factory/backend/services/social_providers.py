"""Bounded offline publication adapters. All identities and receipts here are synthetic."""

import base64
import hashlib
import io
import re
from typing import BinaryIO

import httpx

from factory.backend.discovery.youtube import CHANNEL_ID_RE
from factory.backend.core.ids import canonical_json
from factory.backend.services import social_mock_api
from factory.backend.services.social_capabilities import MAX_BYTES, MAX_CAPTION, policy, validate_media_profile, validate_settings
from factory.backend.services.social_mock_api import ProviderError, ProviderUnknown
from factory.backend.services.publication_attempts import UPLOAD_SCOPE
from factory.backend.services.x_wire import XClient, XWireError
from factory.backend.services.youtube_google import SCOPE as YOUTUBE_READ
from factory.backend.services.youtube_reconciliation import uploaded_video_id
from factory.backend.services.youtube_recovery_reader import validate_session_uri
from factory.backend.services.youtube_upload_initiation import private_upload_request
from factory.backend.services.youtube_upload_chunks import ChunkOutcomeUnknown, read_chunk, send_chunk

CATALOG = {
    "X": {"external_id_example": "14564183", "required_scopes": ["tweet.read", "tweet.write", "users.read", "media.write"],
          "live_gate": "Dedicated account, confirmed public visibility, console rates and exact operator grant."},
    "YOUTUBE": {"external_id_example": "UCaaaaaaaaaaaaaaaaaaaaaa", "required_scopes": [YOUTUBE_READ, UPLOAD_SCOPE],
                "live_gate": "Separate upload consent, exact channel, verified quota buckets and private pilot approval."},
    "INSTAGRAM": {"external_id_example": "17841400000000001",
                  "required_scopes": ["instagram_business_basic", "instagram_business_content_publish"],
                  "live_gate": "Instagram Login, authorized professional account, approved app and media delivery."},
    "TIKTOK": {"external_id_example": "fixture-open-id-0123", "required_scopes": ["user.info.basic", "video.publish"],
               "live_gate": "Creator identity/options, explicit privacy selection, Direct Post review and policy."},
    "THREADS": {"external_id_example": "17841400000000002",
                "required_scopes": ["threads_basic", "threads_content_publish"],
                "live_gate": "Linked Threads identity, approved permissions, verified container and published ID."},
    "BLUESKY": {"external_id_example": "did:plc:ewvi7nxzyoun6zhxrhs64oiz", "required_scopes": ["atproto"],
                "scope_status": "PARTIAL_MOCK_ONLY",
                "live_gate": "Verify end-user record/blob/relay grants for this PDS, PAR, PKCE, DPoP and video service."},
}

for _platform, _spec in CATALOG.items():
    _spec["policy"] = policy(_platform)

_HASH = re.compile(r"[0-9a-f]{64}")
_NUMERIC = re.compile(r"[1-9][0-9]{0,18}")


def diagnose_grant(platform: str, auth_state: str, scopes) -> dict:
    """Report permissions in the local grant. Live credential validity requires a separate flow."""
    required = CATALOG.get(platform, {}).get("required_scopes", ())
    valid_scopes = isinstance(scopes, (list, tuple)) and all(isinstance(s, str) for s in scopes)
    missing = sorted(set(required).difference(scopes if valid_scopes else ()))
    state = "UNKNOWN"
    if platform in CATALOG:
        if auth_state == "MOCK_REVOKED":
            state = "MOCK_REVOKED"
        elif auth_state == "MOCK_GRANTED" and valid_scopes:
            state = "MISSING_SCOPES" if missing else "MOCK_READY"
    return {"state": state, "missing_scopes": missing, "live_verified": False}


def validate_external_id(platform: str, value: object) -> bool:
    if not isinstance(value, str):
        return False
    if platform in ("X", "INSTAGRAM", "THREADS"):
        return _NUMERIC.fullmatch(value) is not None
    if platform == "YOUTUBE":
        return CHANNEL_ID_RE.fullmatch(value) is not None
    if platform == "TIKTOK":
        return re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is not None
    if platform == "BLUESKY":
        # The pilot accepts a PLC DID. A handle can be reassigned; other DID methods need separate tests.
        return re.fullmatch(r"did:plc:[a-z2-7]{24}", value) is not None
    return False


def validate_text(platform: str, text: object) -> bool:
    # An intentionally short fixture caption across platforms; these are not provider maxima.
    return (platform in CATALOG and isinstance(text, str) and bool(text.strip()) and len(text) <= MAX_CAPTION
            and (platform != "YOUTUBE" or ("<" not in text and ">" not in text))
            and all(ch.isprintable() or ch == "\n" for ch in text))


def _seed(platform: str, package: dict) -> bytes:
    key = f"{platform}/{package['external_id']}/{package['manifest_sha256']}"
    return hashlib.sha256(key.encode("ascii")).digest()


def _numeric(seed: bytes) -> str:
    return str(1 + int.from_bytes(seed[:8], "big") % 10**18)


def _native_id(platform: str, package: dict) -> str:
    seed = _seed(platform, package)
    if platform == "YOUTUBE":
        return base64.urlsafe_b64encode(seed).decode("ascii")[:11]
    if platform == "BLUESKY":
        alphabet = "234567abcdefghijklmnopqrstuvwxyz"
        rkey = "3" + "".join(alphabet[b % 32] for b in seed[:12])
        return f"at://{package['external_id']}/app.bsky.feed.post/{rkey}"
    return _numeric(seed)


def validate_receipt(platform: str, package: dict, result: object) -> bool:
    if not isinstance(package, dict) or not isinstance(result, dict):
        return False
    digest = package.get("manifest_sha256")
    target = package.get("external_id")
    if not (package.get("mode") == "MOCK" and package.get("platform") == platform
            and validate_external_id(platform, target) and isinstance(digest, str) and _HASH.fullmatch(digest)):
        return False
    return (result.get("mode") == "MOCK" and result.get("external_id") == target
            and result.get("manifest_sha256") == digest and
            result.get("post_id") == f"mock:{platform}:{_native_id(platform, package)}")


def _verified_media(package: dict, media: BinaryIO | bytes) -> BinaryIO:
    size, digest = package.get("size_bytes"), package.get("sha256")
    if type(size) is not int or not 0 < size <= MAX_BYTES or not isinstance(digest, str) or not _HASH.fullmatch(digest):
        raise ProviderError("INVALID_MEDIA_BINDING")
    stream = io.BytesIO(media) if isinstance(media, bytes) else media
    stream.seek(0)
    sha = hashlib.sha256()
    remaining = size
    while remaining:
        block = stream.read(min(remaining, 1024 * 1024))
        if not block or len(block) > remaining:
            raise ProviderError("MEDIA_CHANGED")
        sha.update(block)
        remaining -= len(block)
    if stream.read(1) or sha.hexdigest() != digest:
        raise ProviderError("MEDIA_CHANGED")
    stream.seek(0)
    return stream


def _x(package: dict, media: BinaryIO, native: str, outcome: str, transport=None) -> str:
    session = _numeric(hashlib.sha256(("media/" + native).encode()).digest())

    def mock(request):
        path = request.url.path
        if request.method == "GET" and path == "/2/users/me":
            return httpx.Response(social_mock_api.preflight_fixture_status(outcome),
                                  json={"data": {"id": package["external_id"]}})
        if request.method == "POST" and path == "/2/media/upload/initialize":
            return httpx.Response(200, json={"data": {"id": session}})
        if request.method == "POST" and path == f"/2/media/upload/{session}/append":
            return httpx.Response(200, json={"data": {"expires_at": 2000000000}})
        if request.method == "POST" and path == f"/2/media/upload/{session}/finalize":
            return httpx.Response(200, json={"data": {"id": session, "processing_info": {"state": "pending"}}})
        if request.method == "GET" and path == "/2/media/upload" and request.url.params.get("media_id") == session:
            return httpx.Response(200, json={"data": {"id": session, "processing_info": {"state": "succeeded"}}})
        if request.method == "POST" and path == "/2/tweets":
            if outcome == "timeout":
                raise httpx.ReadTimeout("synthetic lost acknowledgement")
            if outcome == "unknown":
                return httpx.Response(201, json={"data": {}})
            if outcome == "error":
                return httpx.Response(403)
            return httpx.Response(201, json={"data": {"id": native}})
        raise ProviderError("UNEXPECTED_MOCK_ROUTE")

    with XClient("fixture-x-only", transport or httpx.MockTransport(mock)) as client:
        try:
            if client.me() != package["external_id"]:
                raise ProviderError("MOCK_AUTH_REQUIRED")
        except XWireError as exc:
            raise social_mock_api.refused_preflight(exc.status) from None
        try:
            media_id = client.initialize(package["size_bytes"])
            index = 0
            while block := media.read(4 * 1024 * 1024):
                client.append(media_id, index, block)
                index += 1
            final = client.finalize(media_id)
            if final.state == "pending" or final.state == "in_progress":
                final = client.status(media_id)
            if final.state != "succeeded":
                raise ProviderUnknown("PROCESSING_UNCONFIRMED")
            return client.create_post(package["text"], media_id,
                                      reply_settings=package.get("settings", {}).get("reply_settings"))
        except XWireError as exc:
            if outcome == "error" and transport is None and exc.status == 403:
                raise ProviderError("MOCK_PROVIDER_REJECTED") from None
            raise ProviderUnknown("POST_OUTCOME_UNKNOWN") from None


def _youtube(package: dict, media: BinaryIO, native: str, outcome: str, transport=None) -> str:
    channel, total = package["external_id"], package["size_bytes"]
    fixture_uri = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=local-fixture"

    def mock(request):
        if request.method == "GET" and request.url.path == "/youtube/v3/channels":
            return httpx.Response(social_mock_api.preflight_fixture_status(outcome),
                                  json={"items": [{"kind": "youtube#channel", "id": channel}]})
        if request.method == "POST" and request.url.path == "/upload/youtube/v3/videos":
            return httpx.Response(200, headers={"Location": fixture_uri})
        last = int(request.headers["Content-Range"].split("-")[1].split("/")[0])
        if last + 1 < total:
            return httpx.Response(308, headers={"Range": f"bytes=0-{last}"})
        if outcome == "error":
            return httpx.Response(403, json={"error": {"errors": [{"reason": "forbidden"}]}})
        if outcome == "timeout":
            raise httpx.ReadTimeout("synthetic lost acknowledgement")
        if outcome == "unknown":
            return httpx.Response(201, json={"kind": "youtube#video"})
        return httpx.Response(201, json={"id": native, "kind": "youtube#video", "snippet": {"channelId": channel},
                                        "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}})

    start = 0
    built_in = transport is None
    with (transport or httpx.MockTransport(mock)) as transport:
        identity = social_mock_api._request(transport, "GET", "/youtube/v3/channels?part=id&mine=true", preflight=True)
        items = identity.get("items")
        if not isinstance(items, list) or not any(isinstance(item, dict) and item.get("id") == channel
                                                  and item.get("kind") == "youtube#channel" for item in items):
            raise ProviderError("MOCK_AUTH_REQUIRED")
        metadata = {"snippet": {"title": "Factory offline fixture", "description": package["text"]},
                    "status": {"privacyStatus": package.get("settings", {}).get("privacyStatus", "private")}}
        init_request = private_upload_request(canonical_json(metadata).encode("utf-8"), total, "fixture-only")
        try:
            init = transport.handle_request(init_request)
            try:
                if init.status_code != 200:
                    raise ProviderUnknown("SESSION_UNCONFIRMED")
                uri = validate_session_uri(init.headers.get("Location", ""))
            finally:
                init.close()
        except (ValueError, httpx.TransportError):
            raise ProviderUnknown("SESSION_UNCONFIRMED") from None
        while start < total:
            try:
                reply = send_chunk(transport, uri, "fixture-only", start=start, total=total,
                                   content=read_chunk(media, start, total), channel_id=channel)
            except ChunkOutcomeUnknown as exc:
                if built_in and outcome == "error" and exc.http_status == 403:
                    raise ProviderError("MOCK_PROVIDER_REJECTED") from None
                raise ProviderUnknown("POST_OUTCOME_UNKNOWN") from None
            if reply.status == 308:
                start = reply.received_bytes
                continue
            video = uploaded_video_id(reply.body, channel)
            if video is not None and reply.body["status"].get("privacyStatus") == "private":
                return video
            break
    raise ProviderUnknown("VIDEO_RECEIPT_UNCONFIRMED")


def _read_native_receipt(platform: str, owner: str, result: dict, *, container: str | None = None,
                         processing: dict | None = None) -> str:
    """Validate final evidence independently of the fixture that produced it."""
    if platform in ("INSTAGRAM", "THREADS"):
        state_name = "status_code" if platform == "INSTAGRAM" else "status"
        post = result.get("id")
        if (isinstance(processing, dict) and isinstance(container, str) and _NUMERIC.fullmatch(container)
                and processing.get("id") == container and processing.get(state_name) == "FINISHED"
                and isinstance(post, str) and _NUMERIC.fullmatch(post) and post != container):
            return post
    elif platform == "TIKTOK":
        # The official field spelling is publicaly_available_post_id and its values are int64.
        ids = result.get("publicaly_available_post_id")
        if (result.get("status") == "PUBLISH_COMPLETE" and isinstance(ids, list) and len(ids) == 1
                and type(ids[0]) is int and 0 < ids[0] < 2**63):
            return str(ids[0])
    elif platform == "BLUESKY":
        uri, cid = result.get("uri"), result.get("cid")
        pattern = rf"at://{re.escape(owner)}/app\.bsky\.feed\.post/[234567a-z]{{13}}"
        if (isinstance(uri, str) and re.fullmatch(pattern, uri) and isinstance(cid, str)
                and re.fullmatch(r"bafyre[a-z2-7]{53}", cid)):
            return uri
    raise ProviderUnknown("POST_OUTCOME_UNKNOWN")


def simulate(platform: str, *, package: dict, media: BinaryIO | bytes, outcome: str = "ok",
             transport: httpx.MockTransport | None = None) -> dict:
    if transport is not None and not isinstance(transport, httpx.MockTransport):
        raise TypeError("Only an in-process MockTransport can be used for Social Hub simulation")
    mock_refusals = {"expired": "MOCK_TOKEN_EXPIRED", "quota": "MOCK_QUOTA_EXHAUSTED"}
    if (package.get("mode") != "MOCK" or package.get("platform") != platform or
            not validate_external_id(platform, package.get("external_id")) or
            not validate_text(platform, package.get("text")) or not validate_settings(platform, package.get("settings", {}))
            or outcome not in ("ok", "error", "unknown", "timeout", "auth", "rate_limited", *mock_refusals)):
        raise ProviderError("INVALID_MOCK_PACKAGE")
    digest = package.get("manifest_sha256")
    if not isinstance(digest, str) or not _HASH.fullmatch(digest):
        raise ProviderError("INVALID_MANIFEST")
    stream = _verified_media(package, media)
    if outcome in mock_refusals:
        # Explicit read-only fixture gate before media or post submission; never infer refusal from a lost ACK.
        raise ProviderError(mock_refusals[outcome])
    native = _native_id(platform, package)
    if platform == "X":
        result_id = _x(package, stream, native, outcome, transport)
    elif platform == "YOUTUBE":
        result_id = _youtube(package, stream, native, outcome, transport)
    else:
        if outcome == "error":
            raise ProviderError("MOCK_PROVIDER_REFUSED")
        result_id = social_mock_api.publish(platform, package, stream, native, outcome, _read_native_receipt,
                                           transport=transport)
    receipt = {"mode": "MOCK", "post_id": f"mock:{platform}:{result_id}", "external_id": package["external_id"],
               "manifest_sha256": digest}
    if not validate_receipt(platform, package, receipt):
        raise ProviderUnknown("RECEIPT_MISMATCH")
    return receipt
