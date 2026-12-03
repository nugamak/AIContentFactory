import hashlib
import io

import httpx
import pytest

from factory.backend.services import social_providers as adapters
from factory.backend.services import youtube_upload_chunks


MEDIA = b"local synthetic master payload"


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("mock adapter attempted real transport")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)


def fixture(platform, content=MEDIA):
    return {"mode": "MOCK", "platform": platform, "external_id": adapters.CATALOG[platform]["external_id_example"],
            "text": "Ролик / Clip", "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(),
            "manifest_sha256": "b" * 64}


@pytest.mark.parametrize("platform", adapters.CATALOG)
def test_exact_synthetic_receipt_isolated_by_platform_target_and_manifest(platform):
    package = fixture(platform)
    assert adapters.validate_external_id(platform, package["external_id"])
    got = adapters.simulate(platform, package=package, media=io.BytesIO(MEDIA))
    assert got["post_id"].startswith(f"mock:{platform}:")
    assert adapters.validate_receipt(platform, package, got)
    assert not adapters.validate_receipt(platform, package | {"manifest_sha256": "c" * 64}, got)
    assert not adapters.validate_receipt(platform, package, got | {"external_id": "other-id"})
    assert not adapters.validate_receipt(platform, package, got | {"mode": "LIVE"})
    assert not adapters.validate_receipt(platform, package, got | {"post_id": "foreign-post"})
    other = adapters.simulate(platform, package=package | {"manifest_sha256": "c" * 64}, media=MEDIA)
    assert other["post_id"] != got["post_id"]
    assert adapters.simulate(platform, package=package, media=MEDIA) == got


@pytest.mark.parametrize("platform", adapters.CATALOG)
def test_unknown_and_explicit_rejection_do_not_become_receipts(platform):
    package = fixture(platform)
    with pytest.raises(adapters.ProviderUnknown):
        adapters.simulate(platform, package=package, media=MEDIA, outcome="unknown")
    with pytest.raises(adapters.ProviderError):
        adapters.simulate(platform, package=package, media=MEDIA, outcome="error")


@pytest.mark.parametrize("platform", adapters.CATALOG)
def test_original_media_exact_binding_and_mock_only(platform):
    p = fixture(platform)
    for changed, media in [({"mode": "LIVE"}, MEDIA), ({"external_id": "not/a/destination"}, MEDIA),
                           ({"sha256": "0" * 64}, MEDIA), ({"size_bytes": True}, MEDIA),
                           ({"size_bytes": len(MEDIA) + 1}, MEDIA), ({}, MEDIA + b"x"), ({"text": " "}, MEDIA)]:
        with pytest.raises(adapters.ProviderError):
            adapters.simulate(platform, package=p | changed, media=media)


def test_youtube_accepts_remote_contiguous_chunks_then_scoped_final_receipt(monkeypatch):
    monkeypatch.setattr(youtube_upload_chunks, "CHUNK_SIZE", 256 * 1024)
    original = adapters.send_chunk
    ranges = []

    def observed(transport, uri, access_token, **args):
        assert isinstance(transport, httpx.MockTransport)
        ranges.append((args["start"], len(args["content"])))
        return original(transport, uri, access_token, **args)

    monkeypatch.setattr(adapters, "send_chunk", observed)
    content = bytes(256 * 1024) + b"x"
    package = fixture("YOUTUBE", content)
    out = adapters.simulate("YOUTUBE", package=package, media=io.BytesIO(content))
    assert adapters.validate_receipt("YOUTUBE", package, out)
    assert ranges == [(0, 256 * 1024), (256 * 1024, 1)]


@pytest.mark.parametrize("platform,status_key", [("INSTAGRAM", "status_code"), ("THREADS", "status")])
def test_container_or_wrong_container_status_is_not_a_published_graph_media(platform, status_key):
    for result, processing in [({"id": "345"}, {"id": "345", status_key: "FINISHED"}),
                               ({"id": "456"}, {"id": "555", status_key: "FINISHED"}),
                               ({"id": "456"}, {"id": "345", status_key: "IN_PROGRESS"}),
                               ({}, {"id": "345", status_key: "FINISHED"})]:
        with pytest.raises(adapters.ProviderUnknown):
            adapters._read_native_receipt(platform, "123", result, container="345", processing=processing)


@pytest.mark.parametrize("result", [
    {"publish_id": "handle"}, {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": []},
    {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [True]},
    {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [12, 13]},
])
def test_tiktok_one_real_numeric_post_required(result):
    with pytest.raises(adapters.ProviderUnknown):
        adapters._read_native_receipt("TIKTOK", "open_id", result)


def test_bsky_requires_record_in_expected_repository_and_cid():
    pkg = fixture("BLUESKY")
    owner = pkg["external_id"]
    uri = adapters._native_id("BLUESKY", pkg)
    for result in ({"uri": uri, "cid": "invalid"}, {"uri": uri.replace(owner, "other"), "cid": "bafyre" + "a" * 53}):
        with pytest.raises(adapters.ProviderUnknown):
            adapters._read_native_receipt("BLUESKY", owner, result)
