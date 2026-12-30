"""Meta transport checks. Synthetic resources and locally generated media only."""
from hashlib import sha256
import json
import logging

import httpx
import pytest

from factory.backend.ai.contract import FailureKind
from factory.backend.core import ffmpeg
from factory.backend.core.money import Money
from factory.backend.creative import muse
from factory.backend.creative.server_video import ServerVideo
from factory.backend.settings import Settings
from test_pipeline_prepare import tools_or_skip


TOKEN = "fixture-only-bearer"
INPUT = muse.inputs("Вертикальный тест", "9:16")
DIGEST = sha256(INPUT["prompt"].encode()).hexdigest()
URL = "https://api.meta.ai/v1/videos"
OP = "video_example"
ACK = dict(type="video", object="video", id=OP, model="muse-video-2.0", created_at=1700000000,
           seconds="15", status="queued")
DONE = dict(ACK, size="720x1280", status="completed", completed_at=1700000100, prompt=INPUT["prompt"])


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("No real Meta requests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)


def client(handler, before=lambda *_: None):
    return muse.MetaVideo(TOKEN, before_request=before, transport=httpx.MockTransport(handler))


def receive(provider, directory, *, operation=OP, recipe=INPUT, digest=DIGEST, probe=None):
    return provider.receive(operation, recipe, digest, directory / "take.mp4", probe)


def test_fenced_json_create_and_pinned_download_ignore_cdn(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    tools = tools_or_skip(Settings())
    source = tmp_path / "synthetic.mp4"
    generated = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=720x1280:r=24",
        "-f", "lavfi", "-i", "anullsrc=r=48000", "-t", "15", "-c:v", "libx264",
        "-threads", "2", "-preset", "ultrafast", "-c:a", "aac", "-n", str(source)])
    assert generated.ok, generated.stderr
    data = source.read_bytes()
    events = []

    def handle(request):
        events.append((request.method, str(request.url)))
        assert request.headers["authorization"] == "Bearer " + TOKEN
        assert request.headers["accept-encoding"] == "identity"
        assert "idempotency-key" not in request.headers and "cookie" not in request.headers
        assert TOKEN not in repr(request) + repr(request.headers)
        assert all(0 < t <= 15 for t in request.extensions["timeout"].values())
        if request.method == "POST":
            assert request.headers["content-type"] == "application/json"
            assert json.loads(request.content) == dict(model="muse-video-2.0", prompt=INPUT["prompt"],
                                                       duration=15, ratio="9:16", resolution="720p")
            return httpx.Response(200, json=ACK, headers={"set-cookie": "ignore=this"})
        assert not request.content
        if request.url.path.endswith("/content"):
            assert request.headers["accept"] == "video/mp4"
            return httpx.Response(200, headers={"Content-Type": "video/mp4"}, content=data)
        assert request.headers["accept"] == "application/json"
        return httpx.Response(200, json=dict(DONE, data={"url": "https://unsafe.invalid/signed"}))

    provider = client(handle, lambda kind, operation: events.append((kind, operation)))
    assert provider.estimate == muse.META_ESTIMATE == Money(1_200_000, "USD")
    assert provider.model == "muse-video-2.0" and provider.provider == muse.META_PROVIDER == "meta-muse"
    assert provider.create(INPUT, "") == OP
    assert receive(provider, tmp_path, probe=tools.ffprobe) == {
        "sha256": sha256(data).hexdigest(), "size_bytes": len(data)}
    assert (tmp_path / "take.mp4").read_bytes() == data
    assert events == [
        ("create", None), ("POST", URL), ("status", OP), ("GET", URL + "/" + OP),
        ("content", OP), ("GET", URL + "/" + OP + "/content")]
    assert TOKEN not in repr(provider) + repr(vars(provider)) + caplog.text and INPUT["prompt"] not in caplog.text


def test_simulators_remain_offline_and_injection_is_mock_only():
    assert muse.MuseVideo.estimate == ServerVideo.estimate == Money(0, "USD")
    with pytest.raises(TypeError):
        muse.MuseVideo(None)
    with pytest.raises(TypeError):
        ServerVideo({}, None, "a" * 64)
    with pytest.raises(TypeError):
        muse.MetaVideo(TOKEN, before_request=lambda *_: None, transport=object())
    for token in ("", "a\rb", "a b", "a\nb", None):
        with pytest.raises(muse.ResultError):
            muse.MetaVideo(token, before_request=lambda *_: None)
    with pytest.raises(muse.ResultError):
        muse.MetaVideo(TOKEN, before_request=None)


def test_bad_inputs_or_saved_bindings_do_not_reach_the_guard(tmp_path):
    provider = client(lambda _: pytest.fail("unexpected request"), lambda *_: pytest.fail("unexpected grant"))
    for change in (dict(model="other"), dict(ratio="16:9"), dict(duration=15.0), dict(prompt=" "), dict(prompt="\ud800"),
                   dict(previous_video="url"), dict(reference_images=[]), dict(safety_identifier="user")):
        recipe = dict(INPUT, **change)
        with pytest.raises(muse.ResultError):
            provider.create(recipe, "")
        with pytest.raises(muse.ResultError):
            receive(provider, tmp_path, recipe=recipe)
    with pytest.raises(muse.ResultError):
        provider.create(INPUT, "secondary-key")
    for op in ("video_a/b", "video_a?key=x", "video_a%23", "https://else.invalid", "video_" + TOKEN, "video_", None):
        with pytest.raises(muse.ResultError):
            receive(provider, tmp_path, operation=op)
    with pytest.raises(muse.ResultError):
        receive(provider, tmp_path, digest="0" * 64)


def test_default_transport_options_and_explicit_denial(monkeypatch):
    constructed = []

    def factory(**kwargs):
        constructed.append(kwargs)
        return httpx.MockTransport(lambda _: pytest.fail("the guard denied the request"))

    monkeypatch.setattr(httpx, "HTTPTransport", factory)
    provider = muse.MetaVideo(TOKEN, before_request=lambda *_: False)
    with pytest.raises(muse.ResultError, match="META_REQUEST_BLOCKED"):
        provider.create(INPUT, "")
    assert constructed == [{"trust_env": False, "retries": 0}]


@pytest.mark.parametrize("blocked", ["create", "status", "content"])
def test_each_request_requires_the_current_grant(tmp_path, blocked):
    sent = []

    def guard(kind, operation):
        if kind == blocked:
            raise muse.ResultError("BINDING_CHANGED")

    def handle(request):
        sent.append(request.method)
        return httpx.Response(200, json=ACK if request.method == "POST" else DONE)

    provider = client(handle, guard)
    with pytest.raises(muse.ResultError, match="BINDING_CHANGED"):
        provider.create(INPUT, "")
        receive(provider, tmp_path)
    assert sent == {"create": [], "status": ["POST"], "content": ["POST", "GET"]}[blocked]


@pytest.mark.parametrize("outcome", ["lost", "redirect", "overloaded", "conflict", "oversize", "duplicate"])
def test_no_repeat_on_ambiguous_post_or_untrusted_error(outcome, caplog):
    seen = []

    def handle(request):
        seen.append(str(request.url))
        if outcome == "lost":
            raise httpx.ReadTimeout(TOKEN + INPUT["prompt"], request=request)
        if outcome == "redirect":
            return httpx.Response(307, headers={"Location": "https://other.invalid"})
        if outcome == "overloaded":
            return httpx.Response(503, json={"error": TOKEN})
        if outcome == "oversize":
            return httpx.Response(200, json=dict(ACK, payload="x" * 65536))
        if outcome == "duplicate":
            return httpx.Response(200, headers={"Content-Type": "application/json"},
                                  content='{"id":"video_X",' + json.dumps(ACK)[1:])
        return httpx.Response(200, json=dict(ACK, prompt=TOKEN))

    provider = client(handle)
    with pytest.raises(muse.ResultError) as err:
        provider.create(INPUT, "")
    assert not isinstance(err.value, muse.PollLater)
    assert TOKEN not in repr(err.value) + caplog.text and INPUT["prompt"] not in str(err.value)
    with pytest.raises(muse.ResultError, match="META_CREATE_BLOCKED"):
        provider.create(INPUT, "")
    assert seen == [URL]


@pytest.mark.parametrize("step", ["status", "content", "queued", "in_progress"])
def test_retry_advice_only_for_get_and_no_internal_retries(step, tmp_path):
    seen = []

    def handle(request):
        assert request.method == "GET"
        seen.append(request.url.path)
        if step in ("queued", "in_progress"):
            return httpx.Response(200, json=dict(ACK, status=step))
        if step == "content" and len(seen) == 1:
            return httpx.Response(200, json=DONE)
        return httpx.Response(503 if step == "content" else 429, headers={"Retry-After": "635"})

    with pytest.raises(muse.PollLater) as wait:
        receive(client(handle), tmp_path)
    assert len(seen) == (2 if step == "content" else 1)
    assert wait.value.delay_s == (635 if step in ("content", "status") else 15)
    assert wait.value.content is (step == "content")


@pytest.mark.parametrize("step", ["status", "content"])
@pytest.mark.parametrize("fault", [httpx.ReadError, httpx.ReadTimeout])
def test_interrupted_meta_get_defers_only_the_read(tmp_path, step, fault):
    seen = []

    def handle(request):
        assert request.method == "GET"
        seen.append(request.url.path)
        if step == "content" and len(seen) == 1:
            return httpx.Response(200, json=DONE)
        raise fault(TOKEN, request=request)

    with pytest.raises(muse.PollLater, match="MUSE_READ_FAILED") as wait:
        receive(client(handle), tmp_path)
    assert wait.value.content is (step == "content")
    assert wait.value.delay_s == muse.POLL_SECONDS
    expected = "/v1/videos/" + OP
    assert seen == ([expected, expected + "/content"] if step == "content" else [expected])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("code,kind", [
    ("content_policy_violation", FailureKind.REJECTED), ("service_overloaded", FailureKind.UNAVAILABLE)])
def test_terminal_error_for_this_operation_does_not_authorize_another_post(tmp_path, code, kind):
    seen = []

    def handle(request):
        seen.append(str(request.url))
        return httpx.Response(200, json=dict(DONE, status="failed", error=dict(
            code=code, message=TOKEN, retryable=kind == FailureKind.UNAVAILABLE)))

    with pytest.raises(muse.OperationFailed) as err:
        receive(client(handle), tmp_path)
    assert err.value.kind == kind and err.value.provider == muse.META_PROVIDER
    assert TOKEN not in str(err.value) and seen == [URL + "/" + OP]


def test_invalid_or_mismatched_metadata_never_downloads(tmp_path):
    for change in (dict(type="other"), dict(created_at=True), dict(model="other"), dict(object="bad"),
                   dict(id="video_other"), dict(prompt="changed"), dict(size="1280x720"), dict(seconds=15),
                   dict(size=None), dict(size=""),
                   dict(status="failed", error={"code": "service_overloaded", "retryable": True}),
                   dict(error={"message": TOKEN})):
        def handle(request):
            assert str(request.url) == URL + "/" + OP
            return httpx.Response(200, json=dict(DONE, **change))

        with pytest.raises(muse.ResultError) as err:
            receive(client(handle), tmp_path)
        assert type(err.value) is muse.ResultError


def test_missing_meta_size_still_requires_full_media_validation(tmp_path):
    tools = tools_or_skip(Settings())
    landscape = tmp_path / "landscape.mp4"
    generated = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=1280x720:r=24",
        "-f", "lavfi", "-i", "anullsrc=r=48000", "-t", "15", "-c:v", "libx264",
        "-threads", "2", "-preset", "ultrafast", "-c:a", "aac", "-n", str(landscape)])
    assert generated.ok, generated.stderr
    done = dict(ACK, status="completed")
    seen = []

    def handle(request):
        seen.append((request.method, str(request.url)))
        if request.url.path.endswith("/content"):
            return httpx.Response(200, headers={"Content-Type": "video/mp4"}, content=landscape.read_bytes())
        return httpx.Response(200, json=done)

    with pytest.raises(muse.MediaMismatch):
        receive(client(handle), tmp_path, probe=tools.ffprobe)
    assert seen == [("GET", URL + "/" + OP), ("GET", URL + "/" + OP + "/content")]
    assert list(tmp_path.iterdir()) == [landscape]

    # The mock contract still requires explicit dimensions in its status.
    seen.clear()
    with pytest.raises(muse.ResultError, match="MUSE_RESULT_MISMATCH"):
        receive(muse.MuseVideo(httpx.MockTransport(handle)), tmp_path, probe=tools.ffprobe)
    assert seen == [("GET", "https://muse.invalid/v1/videos/" + OP)]


@pytest.mark.parametrize("bad", ["redirect", "too_big", "signature", "fake", "slow"])
def test_completed_does_not_prove_valid_content(tmp_path, bad, monkeypatch):
    clock = [0]
    monkeypatch.setattr(muse, "monotonic", lambda: clock[0])
    probe = tools_or_skip(Settings()).ffprobe if bad == "fake" else None

    def handle(request):
        if request.url.path.endswith("/" + OP):
            return httpx.Response(200, json=DONE)
        assert str(request.url) == URL + "/" + OP + "/content"
        if bad == "redirect":
            return httpx.Response(302, headers={"Location": "https://other.invalid"})
        if bad == "slow":
            clock[0] += 61
        headers = {"Content-Type": "video/mp4"}
        if bad == "too_big":
            headers["Content-Length"] = str(muse.MAX_BYTES + 1)
        return httpx.Response(200, headers=headers,
                              content=b"0000ftyp" + b"x" * 32 if bad == "fake" else b"not a video")

    with pytest.raises(muse.ResultError) as err:
        receive(client(handle), tmp_path, probe=probe)
    if bad == "slow":
        assert str(err.value) == "MUSE_READ_FAILED"
    assert not list(tmp_path.iterdir())
