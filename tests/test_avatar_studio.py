from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import io
from pathlib import Path
from types import SimpleNamespace
import wave

from tests.loopback_client import TestClient
import pytest
from sqlalchemy import select
from test_creative_library import ROOT, UI, character, studio

from factory.backend.api.app import create_app
from factory.backend.avatar import runtime, service
from factory.backend.avatar.audio import pcm
from factory.backend.core.atomic import sha256_file
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobContext, ResourceUnavailable
from factory.backend.workers.runner import Worker

AVATAR = "/api/accounts/gaming/avatar"
META = {"duration_us": 15_000_000, "width": 540, "height": 960, "fps": 30,
        "audio_codec": "aac", "video_codec": "h264"}


def wav(sample_count=8000):
    output = io.BytesIO()
    with wave.open(output, "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        file.writeframes(b"\xfe\x01" * sample_count)
    return output.getvalue()


def body(api, **changes):
    identity, _ = character(api)
    return {"character_id": identity, "character_version": 1, "audio_sha256": audio(api, wav()),
            "seconds": 15, "profile": "standard", "expression": "natural", "rights": "OWN",
            "rights_basis": "Synthetic speech", "rights_confirmed": True, **changes}


def audio(api, data):
    response = api.post(ROOT + "/references?media=audio&rights=OWN", headers=UI, content=data)
    assert response.status_code == 200
    return response.json()["digest"]


@pytest.fixture
def ready(studio, monkeypatch, migrated, tmp_path):
    api, engine = studio
    model = tmp_path / "model"
    model.mkdir()
    contents = b"unit test only"
    (model / "network.onnx").write_bytes(contents)
    digest = sha256_file(model / "network.onnx")
    monkeypatch.setattr(runtime, "FILES", {"network.onnx": (len(contents), digest)})
    python = tmp_path / "unit-python"
    python.write_bytes(contents)
    settings = migrated.model_copy(update={"avatar_model_dir": model.resolve(), "avatar_python": python.resolve(),
                                           "avatar_python_sha256": digest})
    with TestClient(create_app(settings)) as client:
        yield client, engine, settings


def start(api, payload):
    response = api.post(AVATAR + "/jobs", headers=UI, json=payload)
    assert response.status_code == 202, response.text
    return response.json()


def requests(ready):
    api, engine, settings = ready
    request = body(api)
    receipt = start(api, request)
    return api, engine, settings, request, receipt["job_id"]


def test_pcm_validation_rejects_truncation_and_excess_duration(ready):
    api, _engine, _settings = ready
    assert pcm(wav(), 5)[1:] == (16000, 1)
    for data in (wav()[:-11], wav(80001), wav(7999)):
        response = api.post(AVATAR + "/jobs", headers=UI, json=body(api, seconds=5, audio_sha256=audio(api, data)))
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "AVATAR_WAV_INVALID"


def test_enqueue_concurrent_replay_frozen_version_consent_and_account_isolation(ready):
    api, engine, _settings = ready
    data = body(api)
    refusal = api.post(AVATAR + "/jobs", headers=UI, json={**data, "rights_confirmed": False})
    assert refusal.status_code == 422
    denied = api.post(AVATAR.replace("gaming", "food") + "/jobs", headers=UI, json=data)
    assert denied.json()["detail"]["code"] == "AVATAR_CHARACTER_NOT_FOUND"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: start(api, data), range(2)))
    assert first["job_id"] == second["job_id"]
    assert {first["replayed"], second["replayed"]} == {True, False}
    assert api.put(ROOT + "/characters/" + data["character_id"] + "?expected=1", headers=UI,
                   json={"name": "Edited identity", "person": "fictional", "traits": {}}).status_code == 200
    assert start(api, data)["job_id"] == first["job_id"]
    with engine.connect() as conn:
        row = conn.execute(select(Job.payload, Job.resource_class).where(Job.id == first["job_id"])).one()
        assert row.payload["character_name"] == "Aria" and row.payload["character_version"] == 1
        assert row.resource_class == "GPU"
    assert api.get(AVATAR.replace("gaming", "food")).json()["jobs"] == []
    other_cancel = AVATAR.replace("gaming", "food") + "/jobs/" + first["job_id"] + "/cancel"
    assert api.post(other_cancel, headers=UI).status_code == 404


@pytest.mark.parametrize("damage,code", [
    ("missing", "AVATAR_MODEL_MISSING"), ("same_size", "AVATAR_MODEL_CHANGED"),
])
def test_worker_rechecks_pinned_model_before_launch(ready, damage, code):
    api, engine, settings, _data, job_id = requests(ready)
    pinned = settings.avatar_model_dir / "network.onnx"
    if damage == "missing":
        pinned.unlink()
    else:
        pinned.write_bytes(b"?" * pinned.stat().st_size)
    assert Worker(settings, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job_id) == 0
    record = api.get(AVATAR).json()["jobs"][0]
    assert record["state"] == "FAILED" and record["error"] == code
    assert api.get(AVATAR + "/jobs/" + job_id + "/video").status_code == 409


def test_cancel_active_job_without_exposing_result(ready, monkeypatch):
    api, engine, settings, _data, job_id = requests(ready)

    def cut(ctx, directory, source, recipe):
        assert api.post(AVATAR + "/jobs/" + job_id + "/cancel", headers=UI).json() == {"cancelled": True}
        ctx.cancel.set()
        ctx.check_cancelled()

    monkeypatch.setattr(service, "_render", cut)
    assert Worker(settings, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job_id) == 0
    assert api.get(AVATAR).json()["jobs"][0]["state"] == "CANCELLED"
    assert api.get(AVATAR + "/jobs/" + job_id + "/video").status_code == 409


def test_low_vram_defers_without_running_child(ready, monkeypatch):
    api, engine, settings, _data, job_id = requests(ready)

    @contextmanager
    def low_vram(_ctx):
        raise ResourceUnavailable("VRAM_LOW: synthetic availability check", code="VRAM_LOW")
        yield

    def unexpected(*_args, **_kwargs):
        pytest.fail("A child must not start when the GPU lock refused admission")

    monkeypatch.setattr(JobContext, "gpu", low_vram)
    monkeypatch.setattr(service.ffmpeg, "locate", lambda _candidates: type("Tools", (), {"ffmpeg": Path("ffmpeg"), "ffprobe": True})())
    monkeypatch.setattr(service.ffmpeg, "run", unexpected)
    assert Worker(settings, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job_id) == 0
    assert api.get(AVATAR).json()["jobs"][0]["state"] == "WAITING_RESOURCE"
    assert api.get(AVATAR + "/jobs/" + job_id + "/video").status_code == 409


def test_gpu_worker_rejects_cpu_only_receipt(ready, monkeypatch):
    api, engine, settings, _data, job_id = requests(ready)
    monkeypatch.setattr(JobContext, "gpu", lambda _ctx: nullcontext())
    bins = SimpleNamespace(ffmpeg=Path("ffmpeg"), ffprobe=Path("ffprobe"))
    monkeypatch.setattr(service.ffmpeg, "locate", lambda _candidates: bins)

    def cpu_result(_python, args, **_kwargs):
        assert "--mark-device" not in args
        return SimpleNamespace(ok=True, returncode=0, stdout='{"cuda_heavy": false, "output_frames": 450}')

    monkeypatch.setattr(service.ffmpeg, "run", cpu_result)
    Worker(settings, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job_id)
    record = api.get(AVATAR).json()["jobs"][0]
    assert (record["state"], record["error"]) == ("FAILED", "AVATAR_OUTPUT_INVALID")
    assert api.get(AVATAR + "/jobs/" + job_id + "/video").status_code == 409


def test_restart_reuses_exact_result_and_rejects_tampering(ready, monkeypatch):
    api, engine, settings, _data, job_id = requests(ready)
    store = JobQueue(engine)
    old = Worker(settings, engine, ResourceClass.GPU, idle_exit_s=0)
    lease = store.lease(old.uuid, ResourceClass.GPU, job_id=job_id)
    assert lease
    store.start(lease)
    old_context = JobContext(lease, settings, engine, old.uuid, old.identity)
    new = Worker(settings, engine, ResourceClass.GPU, idle_exit_s=0)
    assert store.lease(new.uuid, ResourceClass.GPU, job_id=job_id) is None
    rendered = []

    def fixture(ctx, directory, _source, _recipe):
        rendered.append(ctx.lease.token)
        directory.mkdir(parents=True)
        path = directory / "fixture.mp4"
        path.write_bytes(b"artifact fence fixture; no generation")
        return path, META, {"fixture": True}

    monkeypatch.setattr(service, "_render", fixture)
    first = service.worker(old_context)
    # The artifact row committed but the worker died before recording job completion.
    assert store.release_owned_by(old.uuid, reason="test worker loss") == [job_id]
    with pytest.raises(LeaseLost):
        service.worker(old_context)
    assert new.run(job_id=job_id) == 0
    assert rendered == [lease.token]
    endpoint = AVATAR + "/jobs/" + job_id
    assert api.get(endpoint + "/video").headers["etag"] == '"' + first["sha256"] + '"'
    with engine.connect() as conn:
        account = conn.scalar(select(Job.account_id).where(Job.id == job_id))
        source = service.artifact(conn, account, job_id)
    file = MediaPaths(settings.media_dir).resolve_rel(account, source["rel_path"])
    file.write_bytes(b"corrupt")
    assert api.get(endpoint + "/video").json()["detail"]["code"] == "AVATAR_ARTIFACT_CHANGED"
    assert api.post(endpoint + "/review", headers=UI, json={"sha256": first["sha256"]}).json()["detail"]["code"] == "AVATAR_ARTIFACT_CHANGED"



def test_whole_openedit_defaults_to_full_length_edl_and_leaves_caption_renderer_intact(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    from factory.backend.review import openedit

    footage = tmp_path / "footage.mp4"
    output = tmp_path / "whole.mp4"
    seen = []

    def run(_program, args, *, cwd, timeout, cancel, env):
        seen.append(args[1])
        assert args[1] == "apply-edl"
        assert timeout == 120.0
        assert env["HTTPS_PROXY"] == "http://127.0.0.1:9"
        assert json.loads((cwd / "whole.json").read_text(encoding="utf-8")) == {
            "sources": {"take": str(footage.resolve())},
            "ranges": [{"source": "take", "start": 0, "end": 15_000_000 / 1_000_000, "mute": True}],
        }
        assert "--keep-levels" in args
        output.write_bytes(b"synthetic EDL result")
        return SimpleNamespace(ok=True)

    monkeypatch.setattr(openedit.ffmpeg, "run", run)
    rt = openedit.Runtime(Path("node"), Path("chrome"), Path("cli.js"), None)
    tools = SimpleNamespace(ffmpeg=Path("ffmpeg"), ffprobe=Path("ffprobe"))
    openedit.render(rt, tools, tmp_path / "openedit", footage, output, None, Path("unused"),
                    None, 0, openedit.Options().model_dump(), 15_000_000, None, lambda: None)
    assert seen == ["apply-edl"]
    assert openedit.ALGO != openedit.WHOLE_ALGO
