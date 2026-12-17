"""Synthetic provider replies. Real downloaded bytes, FFprobe, Daily worker and Review handoff."""
import hashlib
import json
import subprocess
from pathlib import Path

import httpx
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select

from factory import cli
from factory.backend.api.app import create_app
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.creative import replicate_result as result
from factory.backend.database.models import Artifact, ContentItem
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker
from test_creative_library import UI, studio
from test_creative_reference_cut import story
from test_daily_assembly import ok, request_for
from test_pipeline_prepare import media_settings, tools_or_skip

ID = "abc123"
MODEL = "fixture/video"
URL = "https://a.replicate.delivery/media/test?token=signed-example"
DONE = {"id": ID, "status": "succeeded", "model": MODEL, "output": URL}


def offline(monkeypatch, *replies):
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        if len(calls) == 1:
            assert str(request.url) == f"https://api.replicate.com/v1/predictions/{ID}"
            assert request.headers["authorization"] == "Bearer test-only"
        else:
            assert str(request.url) == URL
            assert "authorization" not in request.headers and "cookie" not in request.headers
        reply = replies[len(calls)-1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-only")
    monkeypatch.setattr(result.httpx, "HTTPTransport", lambda **kw: httpx.MockTransport(handle))
    return calls


@pytest.mark.parametrize("changes", [
    {"id": "other"}, {"model": "other/model"}, {"status": "processing"}, {"status": "failed"},
    {"status": "canceled"}, {"data_removed": True}, {"error": "private provider message"},
    {"output": None}, {"output": [URL, URL]}, {"output": "http://replicate.delivery/test"},
    {"output": "https://user@replicate.delivery/test"}, {"output": "https://replicate.delivery.bad.example/x"},
    {"output": "https://notreplicate.delivery/test"}, {"output": "https://replicate.delivery:444/test"},
    {"output": "https://127.0.0.1/test"}, {"output": "https://replicate.delivery/x#secret"},
])
def test_unusable_predictions_never_fetch_media(monkeypatch, tmp_path, changes):
    calls = offline(monkeypatch, httpx.Response(200, json={**DONE, **changes}))
    with pytest.raises(result.ResultError):
        result.fetch(ID, MODEL, tmp_path / "out.mp4", tmp_path / "unused")
    assert len(calls) == 1 and not list(tmp_path.iterdir())


@pytest.mark.parametrize("reply", [
    httpx.Response(307, headers={"location": "https://replicate.delivery/moved"}),
    httpx.Response(403), httpx.Response(200, content=b"html"),
    httpx.Response(200, content=b"short", headers={"Content-Length":"200"}),
    httpx.Response(200, stream=httpx.ByteStream(b"x" * (result.MAX_TAKE + 1))),
    httpx.ReadTimeout("private provider message " + URL),
])
def test_media_failure_is_final_and_redacted(monkeypatch, tmp_path, reply, caplog):
    calls = offline(monkeypatch, httpx.Response(200, json=DONE, headers={"Set-Cookie":"token=private"}), reply)
    with pytest.raises(result.ResultError) as err:
        result.fetch(ID, MODEL, tmp_path / "out.mp4", tmp_path / "unused")
    assert len(calls) == 2 and not list(tmp_path.iterdir())
    assert all(v not in str(err.value)+caplog.text for v in ("private", "signed-example", "test-only"))


def test_preconditions_and_metadata_errors(monkeypatch, tmp_path):
    path = tmp_path / "out.mp4"
    calls = offline(monkeypatch, httpx.Response(401))
    for value in ("../abc", "id?a=b", "a" * 65):
        with pytest.raises(result.ResultError, match="INVALID_PREDICTION"):
            result.fetch(value, MODEL, path, path)
    with pytest.raises(result.ResultError, match="NEW_MP4_PATH_REQUIRED"):
        result.fetch(ID, MODEL, Path("//example.invalid/share/test.mp4"), path)
    assert not calls
    with pytest.raises(result.ResultError, match="PREDICTION_READ_FAILED"):
        result.fetch(ID, MODEL, path, path)
    assert len(calls) == 1
    monkeypatch.delenv("REPLICATE_API_TOKEN")
    with pytest.raises(result.ResultError, match="CREDENTIAL_REQUIRED"):
        result.fetch(ID, MODEL, path, path)


@pytest.mark.parametrize("reply", [
    httpx.Response(200, content=b"not JSON"),
    httpx.Response(200, content=b" " * (512 * 1024 + 1)),
    httpx.Response(302, headers={"location":URL}),
    httpx.Response(200, headers={"content-encoding":"br"}, stream=httpx.ByteStream(b"abc")),
])
def test_invalid_metadata_stops_at_one_get(monkeypatch, tmp_path, reply):
    calls = offline(monkeypatch, reply)
    with pytest.raises(result.ResultError):
        result.fetch(ID, MODEL, tmp_path / "out.mp4", tmp_path / "unused")
    assert len(calls) == 1 and not list(tmp_path.iterdir())


def test_returned_clip_reaches_unapproved_review(story, migrated, tmp_path, monkeypatch, capsys):
    api, engine, _, selected, _, _ = story
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    source = tmp_path / "synthetic.mp4"
    subprocess.run([encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=128x96:rate=24:duration=6", "-c:v", "libx264", "-threads", "1",
                    str(source)], check=True, timeout=30)
    path = tmp_path / "Дубль 1.mp4"
    with monkeypatch.context() as patch:
        patch.setattr(cli, "get_settings", lambda: settings)
        calls = offline(patch, httpx.Response(200, json={**DONE, "output":[URL]}),
                        httpx.Response(200, content=source.read_bytes()))
        args = ["fetch-replicate-video", "--prediction", ID, "--model", MODEL, "--out", str(path)]
        capsys.readouterr()
        assert cli.main(args) == 0
        record = json.loads(capsys.readouterr().out)
        assert record == {"provider": "Replicate abc123", "prediction_id": ID, "model": MODEL,
                          "size_bytes": source.stat().st_size, "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                          "state": "LOCAL_FILE_ONLY"}
        assert cli.main(args) == 1 and len(calls) == 2 and path.read_bytes() == source.read_bytes()
        offline(patch, httpx.Response(200, json=DONE), httpx.Response(200, content=b"0000ftypjunk"))
        with pytest.raises(result.ResultError, match="H264"):
            result.fetch(ID, MODEL, tmp_path / "invalid.mp4", tools.ffprobe)
        assert not (tmp_path / "invalid.mp4").exists()

    root, body = request_for(story)
    shot = ok(api.get(root + "-options"))["shots"][0]
    upload = "/api/accounts/gaming/creative-library/references?media=video&rights=LICENSED"
    ok(api.post(upload, headers=UI, content=path.read_bytes()))
    grant = {"packet_sha256": body["packet_sha256"], "scene_id": shot["scene_id"],
             "direction_sha256": shot["direction_sha256"], "digest": record["sha256"],
             "provider": record["provider"], "rights": "LICENSED", "evidence": "Local test pattern",
             "fictional_visual_only": True}
    attached = ok(api.post(root + "/returned-takes", headers=UI, json=grant))
    body["choices"] = [record["sha256"], *selected[1:]]
    job = ok(api.post(root, headers=UI, json=body))["job_id"]
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with TestClient(create_app(settings)) as restarted:
        receipt = ok(restarted.get(root + "/receipt", params={"job_id":job}))
        shot = receipt["frames"][0]
        assert shot["provider"] == record["provider"] and shot["sha256"] == record["sha256"]
        assert shot["grant_sha256"] == attached["grant_sha256"]
        video = restarted.get(root + "/video", params={"job_id":job})
        assert video.status_code == 200 and hashlib.sha256(video.content).hexdigest() == receipt["sha256"]
        assert receipt["duration_s"] == 15
        handoff = ok(restarted.post(root + "/review", headers=UI, json={"job_id":job, "sha256":receipt["sha256"],
                      "audio_intent":"INTENTIONAL_SILENCE", "rights_confirmed":True}))
        with engine.connect() as conn:
            assert conn.scalar(select(Artifact.sha256).where(Artifact.id == job)) == receipt["sha256"]
            assert conn.execute(select(ContentItem.current_review_decision_id)
                                .where(ContentItem.id == handoff["item_id"])).one() == (None,)
