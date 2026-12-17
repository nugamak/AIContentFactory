"""On-demand checks must never launch a provider or expose operator data."""

from hashlib import sha256

import pytest
from tests.loopback_client import TestClient

from factory import desktop
from factory.backend.api.app import create_app
from factory.backend.avatar import piper_speech
from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.creative import local_script
from factory.backend.services import daily_tools, integrations_service

CHECK = "/api/providers/daily-check/"
UI = {"X-Factory-Request": "1"}


def test_daily_voice_check_requires_explicit_request_and_exact_files(migrated, tmp_path, monkeypatch):
    def write(name):
        file = tmp_path / name
        file.write_bytes(name.encode())
        return file, sha256(file.read_bytes()).hexdigest()

    exe, binary = write("test-runtime.exe")
    model, weights = write("voice.onnx")
    config, metadata = write("voice.onnx.json")
    profile = "piper-denis-ru/1"
    monkeypatch.setattr(piper_speech, "VOICES", {profile: ("voice", weights, metadata)})
    monkeypatch.setattr(piper_speech, "render", lambda *_: pytest.fail("inference"))
    settings = migrated.model_copy(update={"avatar_piper_bin": exe, "avatar_piper_models": tmp_path,
                                          "avatar_piper_sha256": binary})
    with TestClient(create_app(settings)) as api:
        assert api.post(CHECK + "voice").status_code == 403
        assert api.post(CHECK + "anything", headers=UI).status_code == 422
        def status():
            response = api.post(CHECK + "voice", headers=UI)
            assert response.status_code == 200 and str(tmp_path) not in response.text
            return response.json()["voices"][profile]
        assert status() == "VERIFIED"
        preview = desktop.local_settings(tmp_path).model_copy(update={
            "avatar_piper_bin": exe, "avatar_piper_sha256": binary,
        })
        assert desktop.select_voice_folder(preview, model) == profile
        assert desktop.local_settings(tmp_path).avatar_piper_models == tmp_path
        bad = tmp_path / "other"
        bad.mkdir()
        (bad / config.name).write_bytes(config.read_bytes())
        (bad / model.name).write_bytes(b"tampered")
        with pytest.raises(ValueError):
            desktop.select_voice_folder(preview, bad / model.name)
        assert desktop.local_settings(tmp_path).avatar_piper_models == tmp_path
        for file in (model, config, exe):
            original = file.read_bytes()
            file.write_bytes(b"changed")
            assert status() == "CHANGED"
            file.write_bytes(original)
        model.unlink()
        assert status() == "MISSING"


def test_video_only_reads_the_configured_queue_and_returns_no_job_data(settings, monkeypatch):
    seen = []

    def queue(client, method, route):
        seen.append((str(client.client.base_url), method, route))
        return {"queue_running": [[1, "private-job-id"]], "queue_pending": []}

    monkeypatch.setattr(comfy_wire.Comfy, "json", queue)
    cfg = settings.model_copy(update={"gpu_enabled": True, "gpu_vram_margin_mb": 768, "comfy_local_port": None})
    assert daily_tools.inspect_task(cfg, "video")["state"] == "PORT_REQUIRED"
    cfg.comfy_local_port = 18789
    cfg.gpu_enabled = False
    assert daily_tools.inspect_task(cfg, "video")["state"] == "GPU_DISABLED"
    assert seen == []
    cfg.gpu_enabled = True
    assert daily_tools.inspect_task(cfg, "video") == {"state": "QUEUE_REACHABLE", "free_mb_required": 3840}
    assert seen == [("http://127.0.0.1:18789", "GET", "/queue")]
    monkeypatch.setattr(comfy_wire.Comfy, "json", lambda *args: {"queue_pending": []})
    assert daily_tools.inspect_task(cfg, "video")["state"] == "UNREACHABLE"


def test_script_and_edit_are_file_checks_only(settings, monkeypatch, tmp_path):
    cfg = settings.model_copy(update={"gpu_enabled": False})
    assert daily_tools.inspect_task(cfg, "script")["state"] == "GPU_DISABLED"
    cfg.gpu_enabled = True
    monkeypatch.setattr(local_script, "runtime_status", lambda: {"available": True})
    assert daily_tools.inspect_task(cfg, "script") == {"state": "FILES_FOUND"}
    monkeypatch.setattr(local_script, "runtime_status",
                        lambda: {"available": False, "reason": "SCRIPT_MODEL_MISSING_OR_SIZE"})
    assert daily_tools.inspect_task(cfg, "script") == {"state": "MODEL_REQUIRED"}
    monkeypatch.setattr(ffmpeg, "locate", lambda _: None)
    assert daily_tools.inspect_task(cfg, "edit") == {"state": "MISSING_TOOLS"}
    monkeypatch.setattr(ffmpeg, "locate", lambda _: ffmpeg.FFmpegTools(tmp_path / "enc", tmp_path / "probe"))
    assert daily_tools.inspect_task(cfg, "edit") == {"state": "FILES_FOUND"}
    monkeypatch.setattr(daily_tools.captions, "FONT_SHA256", "0" * 64)
    assert daily_tools.inspect_task(cfg, "edit") == {"state": "FONT_CHANGED"}


def test_unknown_gateway_prices_are_not_zero(fast, fast_engine):
    models = integrations_service.roles_view(fast, fast_engine)["models"]
    assert all("tariff" not in m for m in models if not m["priced"])
    mock = next(m for m in models if m["provider"] == "mock")
    assert mock["tariff"] == {"input": 0, "output": 0, "currency": "USD"}
