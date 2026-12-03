"""In-process HTTP fixtures for the four additional publishing protocols.

The reserved origin never resolves to a provider. A MockTransport is mandatory, including for tests
that inject malformed or lost responses. Only status and bound resource IDs leave this module.
"""
import base64
import hashlib
import json
from datetime import UTC, datetime

import httpx


class ProviderError(ValueError):
    """A definite local refusal. Only these codes are appropriate for a job or a user."""

    public_codes = frozenset({
        "MOCK_PROVIDER_REFUSED", "MOCK_TOKEN_EXPIRED", "MOCK_AUTH_REQUIRED", "MOCK_RATE_LIMITED",
        "MOCK_QUOTA_EXHAUSTED",
    })

    @property
    def public_code(self):
        return self.args[0] if self.args and self.args[0] in self.public_codes else "MOCK_PROVIDER_REFUSED"


class ProviderUnknown(Exception):
    """The original submission might have succeeded."""


_ORIGIN = "https://factory-social.invalid"


def _cid(content: bytes) -> str:
    digest = b"\x01\x71\x12\x20" + hashlib.sha256(content).digest()
    return "b" + base64.b32encode(digest).decode().lower().rstrip("=")


def refused_preflight(status):
    # Called only for a known read before any provider-side write in this attempt.
    if status in (401, 403):
        return ProviderError("MOCK_AUTH_REQUIRED")
    if status == 429:
        return ProviderError("MOCK_RATE_LIMITED")
    return ProviderError("MOCK_PROVIDER_REFUSED")


def preflight_fixture_status(outcome):
    return {"auth": 401, "rate_limited": 429}.get(outcome, 200)


def _reply_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Ambiguous response fields")
    return obj


def _response(ack):
    if ack.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("Unexpected response encoding")
    body = bytearray()
    for block in ack.iter_bytes(chunk_size=8192):
        if len(body) + len(block) > 256 * 1024:
            raise ValueError("Oversize response")
        body.extend(block)
    return json.loads(body, object_pairs_hook=_reply_object) if body else {}


def _request(transport, method, path, *, expected=200, preflight=False, **kwargs):
    if not isinstance(transport, httpx.MockTransport):
        raise TypeError("Social fixtures require httpx.MockTransport")
    request = httpx.Request(method, _ORIGIN + path, **kwargs)
    try:
        response = transport.handle_request(request)
    except httpx.TransportError:
        if preflight:
            raise ProviderError("MOCK_PROVIDER_REFUSED") from None
        raise ProviderUnknown("MOCK_RESPONSE_LOST") from None
    try:
        if response.status_code != expected:
            if preflight:
                raise refused_preflight(response.status_code)
            # A proxy error, throttling header or response after a write cannot prove no publication.
            raise ProviderUnknown("MOCK_UNCONFIRMED_RESPONSE")
        value = _response(response)
        if not isinstance(value, dict):
            raise ValueError()
        if value.get("error") and not (path.startswith("/v2/") and
                                       isinstance(value["error"], dict) and value["error"].get("code") == "ok"):
            if preflight:
                raise ProviderError("MOCK_PROVIDER_REFUSED")
            raise ProviderUnknown("MOCK_PROVIDER_ERROR_ENVELOPE")
        return value
    except ProviderError:
        raise
    except (ValueError, httpx.HTTPError, httpx.StreamError, OSError, RecursionError):
        if preflight:
            raise ProviderError("MOCK_PROVIDER_REFUSED") from None
        raise ProviderUnknown("MOCK_INVALID_RESPONSE") from None
    finally:
        response.close()


def _object(value):
    if not isinstance(value, dict):
        raise ProviderUnknown("MOCK_INVALID_RESPONSE")
    return value


def _id(value):
    if not isinstance(value, str) or not value:
        raise ProviderUnknown("MOCK_MISSING_ID")
    return value


def _tiktok_data(response):
    if _object(response.get("error")).get("code") != "ok":
        raise ProviderUnknown("MOCK_INVALID_RESPONSE")
    return _object(response.get("data"))


def _read_tiktok(transport, owner, package, media):
    user = _request(transport, "GET", "/v2/user/info/?fields=open_id", preflight=True)
    try:
        actual = _object(_tiktok_data(user).get("user")).get("open_id")
    except ProviderUnknown:
        raise ProviderError("MOCK_PROVIDER_REFUSED") from None
    if actual != owner:
        raise ProviderError("MOCK_AUTH_REQUIRED")
    creator = _request(transport, "POST", "/v2/post/publish/creator_info/query/", json={}, preflight=True)
    try:
        options = _tiktok_data(creator).get("privacy_level_options")
    except ProviderUnknown:
        raise ProviderError("MOCK_PROVIDER_REFUSED") from None
    # An old Wave A fixture represented a completed public post. Live Direct Post needs explicit consent.
    visibility = package.get("settings", {}).get("privacy_level", "PUBLIC_TO_EVERYONE")
    if not isinstance(options, list) or visibility not in options:
        raise ProviderError("MOCK_AUTH_REQUIRED")
    size = package["size_bytes"]
    init = _request(transport, "POST", "/v2/post/publish/video/init/", json={
        "post_info": {"title": package["text"], "privacy_level": visibility},
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1},
    })
    details = _tiktok_data(init)
    handle = _id(details.get("publish_id"))
    if details.get("upload_url") != _ORIGIN + "/tiktok-upload":
        raise ProviderUnknown("MOCK_UNKNOWN_UPLOAD_DESTINATION")
    _request(transport, "PUT", "/tiktok-upload", expected=201, content=media.read(size),
             headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{size-1}/{size}"})
    status = _request(transport, "POST", "/v2/post/publish/status/fetch/", json={"publish_id": handle})
    return _tiktok_data(status)


def _read_graph(transport, platform, owner, package, check):
    identity = _request(transport, "GET", "/me?fields=id" if platform == "THREADS" else "/me?fields=user_id",
                        preflight=True)
    identity_field = "id" if platform == "THREADS" else "user_id"
    if identity.get(identity_field) != owner:
        raise ProviderError("MOCK_AUTH_REQUIRED")
    threads = platform == "THREADS"
    create = "threads" if threads else "media"
    publish = "threads_publish" if threads else "media_publish"
    state_field = "status" if threads else "status_code"
    params = {"media_type": "VIDEO" if threads else "REELS", "video_url": _ORIGIN + "/media/" + package["sha256"],
              ("text" if threads else "caption"): package["text"]}
    for name, setting in package.get("settings", {}).items():
        params[name] = setting == "true"
    container = _id(_request(transport, "POST", f"/{owner}/{create}", json=params).get("id"))
    if not container.isascii() or not container.isdigit() or len(container) > 19:
        raise ProviderUnknown("MOCK_INVALID_CONTAINER")
    processing = _request(transport, "GET", f"/{container}?fields=id,{state_field}")
    if processing.get(state_field) != "FINISHED" or processing.get("id") != container:
        raise ProviderUnknown("MOCK_PROCESSING_UNCONFIRMED")
    result = _request(transport, "POST", f"/{owner}/{publish}", json={"creation_id": container})
    return check(platform, owner, result, container=container, processing=processing)


def _read_bluesky(transport, owner, package, media, native, check):
    identity = _request(transport, "GET", "/xrpc/com.atproto.server.getSession", preflight=True)
    if identity.get("did") != owner:
        raise ProviderError("MOCK_AUTH_REQUIRED")
    blob = _request(transport, "POST", "/xrpc/com.atproto.repo.uploadBlob", content=media.read(package["size_bytes"]),
                    headers={"Content-Type": "video/mp4"}).get("blob")
    blob = _object(blob)
    if (blob.get("$type") != "blob" or blob.get("mimeType") != "video/mp4"
            or type(blob.get("size")) is not int or blob["size"] != package["size_bytes"]
            or _object(blob.get("ref")).get("$link") != _raw_blob_cid(package["sha256"])):
        raise ProviderUnknown("MOCK_BLOB_MISMATCH")
    record = {"$type": "app.bsky.feed.post", "text": package["text"], "createdAt": datetime.now(UTC).isoformat(),
              "embed": {"$type": "app.bsky.embed.video", "video": blob}}
    if language := package.get("settings", {}).get("lang"):
        record["langs"] = [language]
    key = {"repo": owner, "collection": "app.bsky.feed.post", "rkey": native.rsplit("/", 1)[-1]}
    result = _request(transport, "POST", "/xrpc/com.atproto.repo.createRecord", json={
        **key, "record": record,
    })
    uri = check("BLUESKY", owner, result)
    if uri != native:
        raise ProviderUnknown("MOCK_RECORD_MISMATCH")
    observed = _request(transport, "GET", "/xrpc/com.atproto.repo.getRecord", params={**key, "cid": result["cid"]})
    if observed.get("uri") != uri or observed.get("cid") != result["cid"] or observed.get("value") != record:
        raise ProviderUnknown("MOCK_RECORD_MISMATCH")
    return uri


def _raw_blob_cid(sha256):
    # CIDv1, raw codec and sha2-256 digest for the exact MP4 bytes.
    return "b" + base64.b32encode(b"\x01\x55\x12\x20" + bytes.fromhex(sha256)).decode().lower().rstrip("=")


def _fixture(platform, owner, package, native, outcome):
    """Simulate a first-party response sequence. Handles are deliberately distinct from final IDs."""
    digest = package["sha256"]
    container = str(int(native) + 1) if platform in ("INSTAGRAM", "THREADS") else None
    stored_record = {}

    def reply(request):
        path = request.url.path
        if request.method == "GET" and path in ("/me", "/v2/user/info/", "/xrpc/com.atproto.server.getSession"):
            status = preflight_fixture_status(outcome)
            if status != 200:
                return httpx.Response(status)
        if request.method == "GET" and path == "/me":
            return httpx.Response(200, json={"id" if platform == "THREADS" else "user_id": owner})
        if request.method == "POST" and path in (f"/{owner}/media", f"/{owner}/threads"):
            return httpx.Response(200, json={"id": container})
        if request.method == "GET" and path == f"/{container}":
            return httpx.Response(200, json={"id": container, "status" if platform == "THREADS" else "status_code": "FINISHED"})
        if request.method == "GET" and path == "/v2/user/info/":
            return httpx.Response(200, json={"data": {"user": {"open_id": owner}}, "error": {"code": "ok"}})
        if request.method == "POST" and path == "/v2/post/publish/creator_info/query/":
            return httpx.Response(200, json={"data": {"privacy_level_options": ["SELF_ONLY", "PUBLIC_TO_EVERYONE"]},
                                            "error": {"code": "ok"}})
        if request.method == "POST" and path == "/v2/post/publish/video/init/":
            return httpx.Response(200, json={"data": {"publish_id": "fixture-handle", "upload_url": _ORIGIN + "/tiktok-upload"},
                                            "error": {"code": "ok"}})
        if request.method == "PUT" and path == "/tiktok-upload":
            if hashlib.sha256(request.content).hexdigest() != digest:
                return httpx.Response(400)
            return httpx.Response(201)
        if request.method == "GET" and path == "/xrpc/com.atproto.server.getSession":
            return httpx.Response(200, json={"did": owner})
        if request.method == "POST" and path == "/xrpc/com.atproto.repo.uploadBlob":
            return httpx.Response(200, json={"blob": {"$type": "blob", "ref": {"$link": _raw_blob_cid(hashlib.sha256(request.content).hexdigest())},
                                                      "mimeType": "video/mp4", "size": len(request.content)}})
        if request.method == "GET" and path == "/xrpc/com.atproto.repo.getRecord":
            return httpx.Response(200, json=stored_record)
        if request.method != "POST":
            return httpx.Response(404)
        if outcome == "timeout":
            raise httpx.ReadTimeout("Synthetic unconfirmed delivery")
        if outcome == "unknown":
            return httpx.Response(200, json={})
        if path in (f"/{owner}/media_publish", f"/{owner}/threads_publish"):
            return httpx.Response(200, json={"id": native})
        if path == "/v2/post/publish/status/fetch/":
            ids = [] if package.get("settings", {}).get("privacy_level") == "SELF_ONLY" else [int(native)]
            return httpx.Response(200, json={"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": ids},
                                            "error": {"code": "ok"}})
        if path == "/xrpc/com.atproto.repo.createRecord":
            # A synthetic DAG-CBOR-shaped receipt CID, not a remote repository proof.
            receipt = {"uri": native, "cid": _cid(request.content)}
            stored_record.update(receipt, value=json.loads(request.content)["record"])
            return httpx.Response(200, json=receipt)
        return httpx.Response(404)

    return httpx.MockTransport(reply)


def publish(platform, package, media, native, outcome, check, *, transport=None):
    owner = package["external_id"]
    if transport is not None and not isinstance(transport, httpx.MockTransport):
        raise TypeError("Only in-process fixtures are accepted")
    with (transport or _fixture(platform, owner, package, native, outcome)) as mock:
        if platform in ("INSTAGRAM", "THREADS"):
            return _read_graph(mock, platform, owner, package, check)
        if platform == "TIKTOK":
            return check(platform, owner, _read_tiktok(mock, owner, package, media))
        if platform == "BLUESKY":
            return _read_bluesky(mock, owner, package, media, native, check)
        raise ValueError("Unsupported mock API")
