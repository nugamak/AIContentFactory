"""Receipt boundaries before a Muse result becomes a Review source. Offline only."""
from hashlib import sha256
import json

import httpx
import pytest
from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.creative import muse
from factory.backend.database.models import Artifact, Job
from factory.backend.settings import Settings
from test_pipeline_prepare import tools_or_skip
from test_studio_muse import UI, execute, ok, prepare, studio

INPUT = muse.inputs("sample", "9:16")
DONE = dict(id="video_sample", model=muse.MODEL, object="video", status="completed",
            size="720x1280", seconds="15", prompt=INPUT["prompt"])


def receive(target, reply, probe=None):
    def handle(req):
        assert req.method == "GET" and req.headers["accept-encoding"] == "identity"
        if req.url.path == "/v1/videos/video_sample":
            return httpx.Response(200, json=DONE)
        assert req.url.path == "/v1/videos/video_sample/content"
        return reply

    client = muse.MuseVideo(httpx.MockTransport(handle))
    return client.receive(DONE["id"], INPUT, sha256(b"sample").hexdigest(), target, probe)


@pytest.mark.parametrize("delay", [["645", "635"], ["635, 645"]])
def test_repeated_retry_after_keeps_longest_floor(tmp_path, delay):
    with pytest.raises(muse.PollLater, match="MUSE_GET_503") as wait:
        receive(tmp_path / "out", httpx.Response(503, headers=[("Retry-After", d) for d in delay]))
    assert wait.value.delay_s == 645 and wait.value.content


@pytest.mark.parametrize("headers,error", [
    ({"Content-Length": "7"}, "MUSE_INVALID_RESPONSE"),
    ({"Content-Length": "-1"}, "MUSE_INVALID_RESPONSE"),
    ({"Content-Length": "9"}, "MUSE_RESPONSE_TOO_LARGE"),
    ({"Content-Encoding": "gzip"}, "MUSE_INVALID_RESPONSE"),
    ({}, "MUSE_RESPONSE_TOO_LARGE"),
])
def test_bad_delivery_never_reaches_probe(tmp_path, monkeypatch, headers, error):
    monkeypatch.setattr(muse, "MAX_BYTES", 8)
    response = httpx.Response(200, headers={"Content-Type": "video/mp4", **headers},
                              stream=httpx.ByteStream(b"12345678" if headers else b"123456789"))
    with pytest.raises(muse.ResultError, match=error):
        receive(tmp_path / "out", response)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("payload", [
    '{"id":', '{"id":"video_other",' + json.dumps(DONE)[1:],
    json.dumps(dict(DONE, progress=float("nan"))),
    json.dumps(dict(DONE, error={"message": "untrusted diagnostic"})),
    json.dumps(dict(DONE, status="queued", prompt="other")),
])
def test_conflicting_or_malformed_json_is_terminal_and_redacted(tmp_path, payload):
    def handle(req):
        assert req.url.path in ("/v1/videos", "/v1/videos/video_sample")
        return httpx.Response(200, content=payload, headers={"Content-Type": "application/json"})

    client = muse.MuseVideo(httpx.MockTransport(handle))
    with pytest.raises(muse.ResultError, match="^MUSE_INVALID_(ACK|RESPONSE)$"):
        client.create(INPUT, "unused")
    with pytest.raises(muse.ResultError, match="^MUSE_(INVALID_RESPONSE|RESULT_MISMATCH)$"):
        client.receive(DONE["id"], INPUT, sha256(b"sample").hexdigest(), tmp_path / "out", None)


def test_interrupted_download_keeps_transport_error(tmp_path):
    class Interrupted(httpx.SyncByteStream):
        def __iter__(self):
            yield b"partial"
            raise httpx.ReadError("untrusted diagnostic")

    response = httpx.Response(200, headers={"Content-Type": "video/mp4"}, stream=Interrupted())
    with pytest.raises(muse.ResultError, match="^MUSE_READ_FAILED$"):
        receive(tmp_path / "out", response)
    assert response.is_closed and not list(tmp_path.iterdir())


@pytest.fixture(scope="module")
def signal(tmp_path_factory):
    tools = tools_or_skip(Settings())
    directory = tmp_path_factory.mktemp("muse")
    source = directory / "audio-first.mp4"
    result = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=720x1280:r=24",
        "-f", "lavfi", "-i", "sine=r=48000", "-t", "15", "-map", "1:a", "-map", "0:v",
        "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-c:a", "aac",
        "-movflags", "+faststart", "-n", str(source)])
    assert result.ok, result.stderr
    return tools, source


def mp4(data):
    return httpx.Response(200, content=data, headers={"Content-Type": "Video/MP4 ; test=1"})


def test_audio_first_is_valid_and_does_not_replace_an_existing_file(signal, tmp_path):
    tools, source = signal
    target = tmp_path / "received.mp4"
    data = source.read_bytes()
    assert receive(target, mp4(data), tools.ffprobe) == {"sha256": sha256(data).hexdigest(), "size_bytes": len(data)}
    assert target.read_bytes() == data
    target.write_bytes(b"previous")
    with pytest.raises(FileExistsError):
        receive(target, mp4(data), tools.ffprobe)
    assert list(tmp_path.iterdir()) == [target] and target.read_bytes() == b"previous"


def test_audio_hole_in_full_length_video_is_not_a_source(signal, tmp_path):
    tools, source = signal
    gap = source.with_name("gap.mp4")
    result = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-i", str(source), "-c", "copy", "-bsf:a",
        "noise=drop='between(n,200,299)'", "-movflags", "+faststart", "-n", str(gap)])
    assert result.ok, result.stderr
    with pytest.raises(muse.ResultError, match="MUSE_MEDIA_MISMATCH"):
        receive(tmp_path / "out.mp4", mp4(gap.read_bytes()), tools.ffprobe)
    assert not list(tmp_path.iterdir())


def test_server_stretched_picture_stops_before_review(signal, tmp_path, studio, migrated, monkeypatch):
    from test_studio_server_model import register, save

    tools, source = signal
    wide = tmp_path / "wide.mp4"
    # Keep both encoded streams intact. Only the container says to show 720x1280 as 9:8.
    result = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-i", str(source), "-map", "0", "-c", "copy",
        "-aspect", "9:8", "-n", str(wide)])
    assert result.ok, result.stderr
    api, db = studio
    monkeypatch.setattr(muse, "_sample", lambda *_: wide.read_bytes())
    url, pin = save(api, register(api))
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    execute(migrated, db, job)
    db.dispose()
    info = ok(api.get(url))
    assert info["phase"] == "CHECK_REQUIRED" and info["operation_id"]
    assert not any(info.get(k) for k in ("master", "review", "source_sha256", "recheck", "blocking_reason"))
    assert info["counts"] == dict(create=1, status=1, content=1)
    with db.connect() as conn:
        assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: MUSE_MEDIA_MISMATCH"
        assert not conn.scalar(select(Artifact.id))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == info


def test_truncated_faststart_stops_before_review_and_never_resubmits(studio, migrated, signal, monkeypatch):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data[:len(data) * 2 // 3])
    url, body, job = prepare(api, "normal")
    execute(migrated, db, job)
    info = ok(api.get(url))
    assert info["phase"] == "CHECK_REQUIRED" and info["operation_id"] and not info["review"]
    assert info["counts"] == dict(create=1, status=1, content=1)
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id).where(Artifact.id == job))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == info
