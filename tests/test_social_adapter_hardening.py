"""Provider contracts use only synthetic identities and explicitly local transports."""
import json

import httpx
import pytest

from factory.backend.database.base import make_engine
from factory.backend.services import social_hub as hub
from factory.backend.services import social_mock_api as wire
from factory.backend.services import social_providers as providers
from test_social_hub import baseline, body, destination, env, run_job, schedule
from test_social_providers import MEDIA, fixture


@pytest.fixture(autouse=True)
def no_wire(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Actual network transport reached by a mock test")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)


@pytest.mark.parametrize("platform", providers.CATALOG)
def test_capability_and_scope_provenance(platform):
    spec = providers.CATALOG[platform]
    contract = spec["policy"]
    assert contract["mode"] == "MOCK_ONLY" and contract["live"]["docs"].startswith("https://")
    assert (contract["live"]["cost"], contract["live"]["quota"]) == ("UNKNOWN", "UNKNOWN")
    grants = spec["required_scopes"]
    current = providers.diagnose_grant(platform, "MOCK_GRANTED", grants)
    assert current == {"state": "MOCK_READY", "missing_scopes": [], "live_verified": False}
    assert providers.diagnose_grant(platform, "MOCK_GRANTED", grants[:-1])["missing_scopes"] == grants[-1:]
    assert providers.diagnose_grant(platform, "MOCK_REVOKED", grants)["state"] == "MOCK_REVOKED"
    assert providers.diagnose_grant(platform, "OAUTH", grants)["state"] == "UNKNOWN"
    assert providers.diagnose_grant(platform, "MOCK_GRANTED", "bad")["state"] == "UNKNOWN"
    assert providers.validate_settings(platform, {})
    assert not providers.validate_settings(platform, {"access_token": "untrusted"})
    assert not providers.validate_settings(platform, [])
    field, options = next(iter(contract["mock"]["settings"].items()))
    for option in options:
        assert providers.validate_settings(platform, {field: option})
    assert not providers.validate_settings(platform, {field: True})


@pytest.mark.parametrize("platform", providers.CATALOG)
@pytest.mark.parametrize(("fault", "code"), [
    ("auth", "MOCK_AUTH_REQUIRED"), ("expired", "MOCK_TOKEN_EXPIRED"),
    ("rate_limited", "MOCK_RATE_LIMITED"), ("quota", "MOCK_QUOTA_EXHAUSTED"),
    ("error", "MOCK_PROVIDER_REFUSED"),
])
def test_definite_faults_are_sanitized_and_classified(platform, fault, code):
    with pytest.raises(providers.ProviderError) as error:
        providers.simulate(platform, package=fixture(platform), media=MEDIA, outcome=fault)
    assert error.value.public_code == code


@pytest.mark.parametrize("platform", providers.CATALOG)
def test_unexpected_transport_is_refused_before_any_operation(platform):
    with pytest.raises(TypeError):
        providers.simulate(platform, package=fixture(platform), media=MEDIA, transport=object())


@pytest.mark.parametrize("platform", providers.CATALOG)
def test_rate_limit_injected_on_first_read_never_starts_a_write(platform):
    observed = []
    def rate_limited(request):
        observed.append(request.method)
        return httpx.Response(429, json={"error": "sensitive fixture detail"})
    with pytest.raises(providers.ProviderError) as exc:
        providers.simulate(platform, package=fixture(platform), media=MEDIA, transport=httpx.MockTransport(rate_limited))
    assert observed == ["GET"]
    assert exc.value.public_code == "MOCK_RATE_LIMITED"
    assert "sensitive" not in str(exc.value)


@pytest.mark.parametrize("platform", ("INSTAGRAM", "THREADS", "TIKTOK", "BLUESKY"))
def test_completed_native_exchange_serializes_intent_and_uses_final_id(platform):
    pkg = fixture(platform)
    suggested = {"INSTAGRAM": {"share_to_feed": "false"}, "THREADS": {"is_made_with_ai": "true"},
                 "TIKTOK": {"privacy_level": "PUBLIC_TO_EVERYONE"}, "BLUESKY": {"lang": "ru"}}
    pkg["settings"] = suggested[platform]
    native = providers._native_id(platform, pkg)
    source = wire._fixture(platform, pkg["external_id"], pkg, native, "ok")
    sent = []
    def trace(request):
        sent.append(request)
        return source.handle_request(request)
    output = providers.simulate(platform, package=pkg, media=MEDIA, transport=httpx.MockTransport(trace))
    assert providers.validate_receipt(platform, pkg, output)
    assert all(r.url.host == "factory-social.invalid" for r in sent)
    owner = pkg["external_id"]
    if platform in ("INSTAGRAM", "THREADS"):
        suffix = "threads" if platform == "THREADS" else "media"
        assert [(r.method, r.url.path) for r in sent] == [
            ("GET", "/me"), ("POST", f"/{owner}/{suffix}"), ("GET", "/" + str(int(native) + 1)),
            ("POST", f"/{owner}/{suffix}_publish")]
        container = json.loads(sent[1].content)
        field = next(iter(suggested[platform]))
        assert container[field] is (platform == "THREADS")
        assert container["text" if platform == "THREADS" else "caption"] == pkg["text"]
        assert container["video_url"] == "https://factory-social.invalid/media/" + pkg["sha256"]
        assert json.loads(sent[-1].content) == {"creation_id": str(int(native) + 1)}
    elif platform == "TIKTOK":
        assert [r.url.path for r in sent] == ["/v2/user/info/", "/v2/post/publish/creator_info/query/",
            "/v2/post/publish/video/init/", "/tiktok-upload", "/v2/post/publish/status/fetch/"]
        init = json.loads(sent[2].content)
        assert init["post_info"] == {"title": pkg["text"], "privacy_level": "PUBLIC_TO_EVERYONE"}
        assert init["source_info"] == {"source": "FILE_UPLOAD", "video_size": len(MEDIA),
                                      "chunk_size": len(MEDIA), "total_chunk_count": 1}
        assert sent[3].content == MEDIA and sent[3].headers["Content-Range"] == f"bytes 0-{len(MEDIA)-1}/{len(MEDIA)}"
        assert json.loads(sent[4].content) == {"publish_id": "fixture-handle"}
    else:
        assert [r.url.path for r in sent] == ["/xrpc/com.atproto.server.getSession",
                                              "/xrpc/com.atproto.repo.uploadBlob", "/xrpc/com.atproto.repo.createRecord",
                                              "/xrpc/com.atproto.repo.getRecord"]
        request = json.loads(sent[2].content)
        assert request["repo"] == owner and request["rkey"] == native.rsplit("/", 1)[-1]
        assert sent[-1].url.params["repo"] == owner and sent[-1].url.params["rkey"] == request["rkey"]
        assert request["record"]["langs"] == ["ru"] and request["record"]["text"] == pkg["text"]
        assert request["record"]["embed"]["video"]["ref"]["$link"] == wire._raw_blob_cid(pkg["sha256"])
        assert sent[1].content == MEDIA


def test_x_and_youtube_preserve_platform_settings_on_the_actual_request(monkeypatch):
    from factory.backend.services import x_wire
    observed = []
    x_call = x_wire.XClient._data
    def trace_x(self, method, path, *args, **kwargs):
        if path == "/2/tweets":
            observed.append(kwargs["json"])
        return x_call(self, method, path, *args, **kwargs)
    monkeypatch.setattr(x_wire.XClient, "_data", trace_x)
    x = fixture("X") | {"settings": {"reply_settings": "following"}}
    assert providers.validate_receipt("X", x, providers.simulate("X", package=x, media=MEDIA))
    assert len(observed) == 1 and observed[0]["reply_settings"] == "following" and observed[0]["text"] == x["text"]

    yt_call = providers.private_upload_request
    def trace_yt(metadata, size, token):
        observed.append(json.loads(metadata))
        return yt_call(metadata, size, token)
    monkeypatch.setattr(providers, "private_upload_request", trace_yt)
    yt = fixture("YOUTUBE") | {"settings": {"privacyStatus": "private"}}
    assert providers.validate_receipt("YOUTUBE", yt, providers.simulate("YOUTUBE", package=yt, media=MEDIA))
    assert observed[1]["status"] == {"privacyStatus": "private"}
    assert observed[1]["snippet"]["description"] == yt["text"]
    assert not providers.validate_text("YOUTUBE", "Angle <brackets>")


def test_private_tiktok_completion_is_not_a_public_post_id():
    pkg = fixture("TIKTOK") | {"settings": {"privacy_level": "SELF_ONLY"}}
    with pytest.raises(providers.ProviderUnknown):
        providers.simulate("TIKTOK", package=pkg, media=MEDIA)


def test_streamed_and_ambiguous_provider_acknowledgements():
    def reply(payload):
        return httpx.MockTransport(lambda _: httpx.Response(200, stream=httpx.ByteStream(payload)))
    assert wire._request(reply(b'{"id":"12"}'), "POST", "/fixture") == {"id": "12"}
    for bad in (b'{"id":"123","id":"12"}', b'{"id":', b" " * 262145):
        with pytest.raises(providers.ProviderUnknown):
            wire._request(reply(bad), "POST", "/fixture")
        with pytest.raises(providers.ProviderError) as error:
            wire._request(reply(bad), "GET", "/me", preflight=True)
        assert error.value.public_code == "MOCK_PROVIDER_REFUSED"


@pytest.mark.parametrize(("platform", "disputed_path"), [
    ("BLUESKY", "/xrpc/com.atproto.repo.uploadBlob"), ("BLUESKY", "/xrpc/com.atproto.repo.getRecord"),
    ("TIKTOK", "/v2/post/publish/video/init/"), ("INSTAGRAM", "/media_publish"), ("THREADS", "/threads_publish"),
])
def test_untrusted_ack_or_destination_stops_next_operation(platform, disputed_path):
    pkg = fixture(platform)
    native = providers._native_id(platform, pkg)
    original = wire._fixture(platform, pkg["external_id"], pkg, native, "ok")
    calls = []
    def inject(request):
        calls.append(request.url.path)
        reply = original.handle_request(request)
        if not request.url.path.endswith(disputed_path):
            return reply
        data = reply.json()
        if disputed_path.endswith("uploadBlob"):
            data["blob"]["ref"]["$link"] = wire._raw_blob_cid("1" * 64)
        elif disputed_path.endswith("getRecord"):
            data["value"]["text"] = "different caption"
        elif platform == "TIKTOK":
            data["data"]["upload_url"] = "https://untrusted.invalid/target"
        else:
            data["error"] = {"message": "partial result"}
        return httpx.Response(200, json=data)
    with pytest.raises(providers.ProviderUnknown):
        providers.simulate(platform, package=pkg, media=MEDIA, transport=httpx.MockTransport(inject))
    assert calls[-1].endswith(disputed_path) and calls.count(calls[-1]) == 1


@pytest.mark.parametrize("platform", ("INSTAGRAM", "THREADS", "TIKTOK", "BLUESKY"))
def test_mismatching_identity_stops_before_media_or_final_write(platform):
    pkg = fixture(platform)
    calls = []
    def foreign(request):
        calls.append(request.method)
        return httpx.Response(200, json={"id": "321", "user_id": "321", "did": "foreign",
                                          "data": {"user": {"open_id": "foreign"}}, "error": {"code": "ok"}}
                              if platform == "TIKTOK" else {"id": "321", "user_id": "321", "did": "foreign"})
    with pytest.raises(providers.ProviderError) as exc:
        providers.simulate(platform, package=pkg, media=MEDIA, transport=httpx.MockTransport(foreign))
    assert calls == ["GET"] and exc.value.public_code == "MOCK_AUTH_REQUIRED"


@pytest.mark.parametrize("platform", providers.CATALOG)
def test_unknown_on_final_response_survives_database_reopen_for_each_provider(env, platform):
    link = destination(env, platform=platform)
    job, = schedule(env, body(env, link))
    dispatched = []
    def cutoff(name, **kwargs):
        dispatched.append(name)
        return providers.simulate(name, **kwargs, outcome="timeout")
    report = run_job(env, job, cutoff)
    assert report["state"] == "PUBLISH_STATUS_UNKNOWN"
    assert report["post_id"] is None
    fresh = make_engine(env.settings.db_url)
    try:
        result = hub.run_now(fresh, env.paths, env.account, job, adapter=cutoff)
        assert result["id"] == job and result["state"] == "PUBLISH_STATUS_UNKNOWN"
        assert [entry["kind"] for entry in result["events"]] == ["SCHEDULED", "SUBMITTING", "UNKNOWN"]
        assert dispatched == [platform]
    finally:
        fresh.dispose()


@pytest.mark.parametrize("platform", providers.CATALOG)
def test_approved_media_profile_is_bounded_and_platform_specific(platform):
    info = {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "width": 720, "height": 1280,
            "video_codec": "h264", "audio_codec": "aac", "duration_us": 15_000_000, "fps": 30}
    assert providers.validate_media_profile(platform, info, 128)
    assert not providers.validate_media_profile(platform, info, providers.MAX_BYTES + 1)
    for invalid in [{"duration_us": True}, {"format_name": "matroska"}, {"fps": None}, {"video_codec": "vp9"}]:
        assert not providers.validate_media_profile(platform, info | invalid, 128)
    if platform == "TIKTOK":
        assert not providers.validate_media_profile(platform, info | {"height": 359}, 128)
    if platform in ("INSTAGRAM", "THREADS", "TIKTOK"):
        assert not providers.validate_media_profile(platform, info | {"fps": 14}, 128)
