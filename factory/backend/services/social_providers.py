"""Bounded offline publication adapters. All identities and receipts here are synthetic."""

import base64
import hashlib
import io
import re
from typing import BinaryIO

import httpx

from factory.backend.discovery.youtube import CHANNEL_ID_RE
from factory.backend.services.publication_attempts import UPLOAD_SCOPE
from factory.backend.services.x_wire import XClient, XWireError
from factory.backend.services.youtube_google import SCOPE as YOUTUBE_READ
from factory.backend.services.youtube_reconciliation import uploaded_video_id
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

MAX_BYTES = 16 * 1024 * 1024
_HASH = re.compile(r"[0-9a-f]{64}")
_NUMERIC = re.compile(r"[1-9][0-9]{0,18}")


class ProviderError(ValueError):
    """Definite local validation or simulated provider rejection."""


class ProviderUnknown(Exception):
    """Insufficient evidence of a remote outcome. The operation must not be blindly repeated."""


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
    return (platform in CATALOG and isinstance(text, str) and bool(text.strip()) and len(text) <= 120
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


def _x(package: dict, media: BinaryIO, native: str, outcome: str) -> str:
    session = _numeric(hashlib.sha256(("media/" + native).encode()).digest())

    def mock(request):
        path = request.url.path
        if request.method == "GET" and path == "/2/users/me":
            return httpx.Response(200, json={"data": {"id": package["external_id"]}})
        if request.method == "POST" and path == "/2/media/upload/initialize":
            return httpx.Response(200, json={"data": {"id": session}})
        if request.method == "POST" and path == f"/2/media/upload/{session}/append":
            return httpx.Response(200, json={"data": {"expires_at": 2000000000}})
        if request.method == "POST" and path == f"/2/media/upload/{session}/finalize":
            return httpx.Response(200, json={"data": {"id": session, "processing_info": {"state": "pending"}}})
        if request.method == "GET" and path == "/2/media/upload" and request.url.params.get("media_id") == session:
            return httpx.Response(200, json={"data": {"id": session, "processing_info": {"state": "succeeded"}}})
        if request.method == "POST" and path == "/2/tweets":
            if outcome == "unknown":
                raise httpx.ReadTimeout("synthetic lost acknowledgement")
            if outcome == "error":
                return httpx.Response(403)
            return httpx.Response(201, json={"data": {"id": native}})
        raise ProviderError("UNEXPECTED_MOCK_ROUTE")

    with XClient("fixture-x-only", httpx.MockTransport(mock)) as client:
        if client.me() != package["external_id"]:
            raise ProviderError("DESTINATION_CHANGED")
        media_id = client.initialize(package["size_bytes"])
        index = 0
        while block := media.read(4 * 1024 * 1024):
            client.append(media_id, index, block)
            index += 1
        if client.finalize(media_id).state != "pending" or client.status(media_id).state != "succeeded":
            raise ProviderUnknown("PROCESSING_UNCONFIRMED")
        try:
            return client.create_post(package["text"], media_id)
        except XWireError as exc:
            if exc.status == 403:
                raise ProviderError("MOCK_PROVIDER_REJECTED") from None
            raise ProviderUnknown("POST_OUTCOME_UNKNOWN") from None


def _youtube(package: dict, media: BinaryIO, native: str, outcome: str) -> str:
    channel, total = package["external_id"], package["size_bytes"]
    uri = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=local-fixture"

    def mock(request):
        last = int(request.headers["Content-Range"].split("-")[1].split("/")[0])
        if last + 1 < total:
            return httpx.Response(308, headers={"Range": f"bytes=0-{last}"})
        if outcome == "error":
            return httpx.Response(403, json={"error": {"errors": [{"reason": "forbidden"}]}})
        if outcome == "unknown":
            raise httpx.ReadTimeout("synthetic lost acknowledgement")
        return httpx.Response(201, json={"id": native, "kind": "youtube#video", "snippet": {"channelId": channel},
                                        "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}})

    start = 0
    with httpx.MockTransport(mock) as transport:
        while start < total:
            try:
                reply = send_chunk(transport, uri, "fixture-only", start=start, total=total,
                                   content=read_chunk(media, start, total), channel_id=channel)
            except ChunkOutcomeUnknown as exc:
                if exc.http_status == 403:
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


def _social_result(platform: str, package: dict, native: str, outcome: str) -> str:
    # Native-shaped local response fixtures only. No remote media URL, upload or live grants are created.
    if outcome == "error":
        raise ProviderError("MOCK_PROVIDER_REJECTED")
    owner = package["external_id"]
    if platform in ("INSTAGRAM", "THREADS"):
        container = _numeric(hashlib.sha256(("container/" + native).encode()).digest())
        state_name = "status_code" if platform == "INSTAGRAM" else "status"
        return _read_native_receipt(platform, owner, {} if outcome == "unknown" else {"id": native},
                                    container=container, processing={"id": container, state_name: "FINISHED"})
    if platform == "TIKTOK":
        result = {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [] if outcome == "unknown" else [int(native)]}
    else:
        cid = "b" + base64.b32encode(b"\x01\x71\x12\x20" + _seed(platform, package)).decode().lower().rstrip("=")
        result = {"uri": native} if outcome == "unknown" else {"uri": native, "cid": cid}
    return _read_native_receipt(platform, owner, result)


def simulate(platform: str, *, package: dict, media: BinaryIO | bytes, outcome: str = "ok") -> dict:
    if (package.get("mode") != "MOCK" or package.get("platform") != platform or
            not validate_external_id(platform, package.get("external_id")) or
            not validate_text(platform, package.get("text")) or outcome not in ("ok", "error", "unknown")):
        raise ProviderError("INVALID_MOCK_PACKAGE")
    digest = package.get("manifest_sha256")
    if not isinstance(digest, str) or not _HASH.fullmatch(digest):
        raise ProviderError("INVALID_MANIFEST")
    stream = _verified_media(package, media)
    native = _native_id(platform, package)
    if platform == "X":
        result_id = _x(package, stream, native, outcome)
    elif platform == "YOUTUBE":
        result_id = _youtube(package, stream, native, outcome)
    else:
        result_id = _social_result(platform, package, native, outcome)
    receipt = {"mode": "MOCK", "post_id": f"mock:{platform}:{result_id}", "external_id": package["external_id"],
               "manifest_sha256": digest}
    if not validate_receipt(platform, package, receipt):
        raise ProviderUnknown("RECEIPT_MISMATCH")
    return receipt
