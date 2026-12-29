"""Receipt boundaries before a Muse result becomes a Review source. Offline only."""
from hashlib import sha256
import json

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.core import ffmpeg
from factory.backend.core.process import current_identity
from factory.backend.creative import muse
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_muse
from factory.backend.settings import Settings
from factory.backend.workers.context import JobContext
from test_pipeline_prepare import tools_or_skip
from test_studio_muse import UI, execute, ok, prepare, studio
from test_studio_muse_failure import ledger
from test_studio_muse_recheck import expire
from test_studio_server_outcomes import cannot_repeat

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


def test_inconclusive_probe_does_not_confirm_a_media_mismatch(monkeypatch, tmp_path):
    report = dict(
        streams=[dict(codec_type="video", codec_name="h264", width=720, height=1280,
                      avg_frame_rate="24/1", nb_frames="360"),
                 dict(codec_type="audio", codec_name="aac", sample_rate="48000")],
        format={"duration": "15", "nb_streams": 2}, frames=[dict(media_type="video", pts_time="0")])
    partial = json.dumps(report)
    for result in (ffmpeg.RunResult(ffmpeg.TIMEOUT_RC, partial, ""), ffmpeg.RunResult(1, partial, ""),
                   ffmpeg.RunResult(0, partial, "decoder error"), ffmpeg.RunResult(0, "{", ""),
                   ffmpeg.RunResult(0, json.dumps(dict(report, frames={})), "")):
        monkeypatch.setattr(ffmpeg, "run", lambda *_args, **_kw: result)
        with pytest.raises(muse.ResultError, match="MUSE_MEDIA_MISMATCH") as error:
            muse._check_media(tmp_path / "probe", tmp_path / "sample.mp4")
        assert not isinstance(error.value, muse.MediaMismatch)


def test_incomplete_stream_inventory_is_not_proof_of_missing_audio(monkeypatch, tmp_path):
    video = dict(codec_type="video", codec_name="h264", nb_read_frames="1")
    report = dict(streams=[video], format={"duration": "15", "nb_streams": 1},
                  frames=[dict(media_type="video", pts_time="0")])
    for fields in (dict(format={"duration": "15"}), dict(format={"duration": "15", "nb_streams": 2}),
                   dict(format={"nb_streams": 1}), dict(streams=[{}]), dict(frames=[]),
                   dict(frames=[dict(media_type="audio")]), dict(streams=[dict(codec_type="video", codec_name="h264")]),
                   dict(streams=[dict(video, nb_read_frames="2")])):
        result = ffmpeg.RunResult(0, json.dumps(report | fields), "")
        monkeypatch.setattr(ffmpeg, "run", lambda *_args, **_kw: result)
        with pytest.raises(muse.ResultError, match="MUSE_MEDIA_MISMATCH") as error:
            muse._check_media(tmp_path / "probe", tmp_path / "sample.mp4")
        assert not isinstance(error.value, muse.MediaMismatch)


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
    with pytest.raises(muse.MediaMismatch, match="MUSE_MEDIA_MISMATCH"):
        receive(tmp_path / "out.mp4", mp4(gap.read_bytes()), tools.ffprobe)
    assert not list(tmp_path.iterdir())


@pytest.fixture
def incompatible_video(signal, tmp_path, monkeypatch, request):
    tools, source = signal
    target = tmp_path / "delivery.mp4"
    # Keep encoded packets intact. Change only the container aspect or the track selection.
    options = {"wide": ["-map", "0", "-aspect", "9:8"], "silent": ["-map", "0:v:0", "-an"],
               "audio-only": ["-map", "0:a:0", "-vn"]}
    result = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-i", str(source), *options[getattr(request, "param", "wide")],
        "-c", "copy", "-n", str(target)])
    assert result.ok, result.stderr
    monkeypatch.setattr(muse, "_sample", lambda *_: target.read_bytes())


@pytest.mark.parametrize("incompatible_video", ["wide", "silent", "audio-only"], indirect=True)
def test_server_invalid_media_stops_before_review(incompatible_video, studio, migrated):
    from test_studio_server_model import register, save

    api, db = studio
    url, pin = save(api, register(api))
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    execute(migrated, db, job)
    db.dispose()
    info = ok(api.get(url))
    assert info["phase"] == "CHECK_REQUIRED" and info["operation_id"]
    assert not any(info.get(k) for k in ("master", "review", "source_sha256", "recheck"))
    assert info["blocking_reason"] == "MEDIA_INVALID"
    call = ledger(db, job)
    assert (call.state, call.error_class) == ("OUTCOME_UNKNOWN", "INVALID_OUTPUT")
    assert call.finished_at and not call.success and not call.output_sha256
    assert info["counts"] == dict(create=1, status=1, content=1)
    with db.connect() as conn:
        assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: MUSE_MEDIA_MISMATCH"
        assert not conn.scalar(select(Artifact.id))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == info


@pytest.mark.parametrize("manual,damage,incompatible_video", [
    (False, None, "wide"), (True, None, "wide"), (False, "job", "wide"), (True, "call", "wide"),
    (False, None, "silent"), (True, None, "silent"),
], indirect=["incompatible_video"])
def test_invalid_video_reclaim_never_reads_again(incompatible_video, studio, migrated, monkeypatch, manual, damage):
    api, db = studio
    if manual:
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 503, "15")])
        pin = {k: payload[k] for k in ("sha256", "confirmed")}
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    else:
        url, pin, job = prepare(api, "normal")
    queue, owner = JobQueue(db), "W" * 26
    lease = queue.lease(owner, ResourceClass.CPU, job_id=job)
    queue.start(lease)
    with pytest.raises(PermanentJobError, match="MUSE_MEDIA_MISMATCH"):
        studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
    before = ledger(db, job)
    assert (before.state, before.error_class) == ("OUTCOME_UNKNOWN", "INVALID_OUTPUT")
    assert before.finished_at and not before.success and not before.output_sha256
    assert "blocking_reason" not in ok(api.get(url))
    # Neither half of the receipt alone can prove the reason or reopen the transport.
    if damage:
        with write_transaction(db) as conn:
            if damage == "call":
                conn.execute(update(AICall).where(AICall.job_id == job).values(error_class="TIMEOUT"))
            else:
                conn.execute(update(Job).where(Job.id == job).values(result=None))
        before = ledger(db, job)
    db.dispose()
    assert queue.reclaim_owned_by(owner, reason="before Queue.fail") == [job]
    execute(migrated, db, job)
    assert ledger(db, job) == before
    info = cannot_repeat(api, url, pin, job)
    assert info["counts"] == dict(create=1, status=2 if manual else 1, content=1)
    assert info["operation_id"] == before.provider_meta["id"]
    assert info.get("blocking_reason") == (None if damage else "MEDIA_INVALID")


@pytest.mark.parametrize("change", ["cancel", "reclaim", "operation", "prompt", "cost"])
def test_late_media_check_cannot_settle_changed_job(incompatible_video, studio, migrated, monkeypatch, change):
    api, db = studio
    _, _, job = prepare(api, "normal")
    queue, owner = JobQueue(db), "W" * 26
    lease = queue.lease(owner, ResourceClass.CPU, job_id=job)
    queue.start(lease)
    check = muse._check_media

    def race(probe, path):
        if change == "cancel":
            assert queue.cancel(job)
        elif change == "reclaim":
            assert queue.reclaim_owned_by(owner, reason="lost during probe") == [job]
        else:
            patch = {"operation": dict(provider_meta={"id": "video_other"}), "prompt": dict(prompt_sha256="0"*64),
                     "cost": dict(actual_cost_currency=None, actual_cost_micros=None)}
            with write_transaction(db) as conn:
                conn.execute(update(AICall).where(AICall.job_id == job).values(**patch[change]))
        check(probe, path)

    monkeypatch.setattr(muse, "_check_media", race)
    lost = change in ("cancel", "reclaim")
    with pytest.raises(LeaseLost if lost else PermanentJobError, match=None if lost else "MUSE_OPERATION_CHANGED"):
        studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
    call = ledger(db, job)
    assert call.state == "SUBMITTING" and not call.error_class and not call.finished_at
    with db.connect() as conn:
        assert conn.scalar(select(Job.result).where(Job.id == job)) is None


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
