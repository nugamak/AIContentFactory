"""An explicit metadata session may not enable any other provider or write a global preference."""

import pytest

from factory import desktop
from factory.backend.asr import prepare_model
from factory.backend.asr.backend import AsrError
from factory.backend.database.models import AICall, DiscoveryRun
from factory.backend.workers.supervisor import worker_env
from tests.test_discovery import disc, make_profile, rows, run_now  # noqa: F401


def test_discovery_session_opt_in_and_worker_limits(tmp_path, monkeypatch):
    for option in ("DESKTOP_DISCOVERY_ONLY", "GPU_ENABLED", "SOCPUBLIC_ENABLED", "AI_MOCK_ENABLED"):
        monkeypatch.setenv("FACTORY_" + option, "true")
    monkeypatch.setenv("FACTORY_NET_WORKERS", "2")
    chosen = desktop.session_settings(tmp_path, ["--discovery"])
    assert chosen.cpu_workers == chosen.net_workers == 1
    assert not chosen.ai_workers and not chosen.pub_workers and not chosen.gpu_enabled
    assert not chosen.ai_mock_enabled and not chosen.socpublic_enabled
    assert worker_env(chosen)["FACTORY_DESKTOP_DISCOVERY_ONLY"] == "true"
    for args in ([], ["--local-gpu"]):
        default = desktop.session_settings(tmp_path, args)
        assert default.data_dir == chosen.data_dir
        assert not default.net_workers and not default.desktop_discovery_only
    with pytest.raises(ValueError):
        desktop.session_settings(tmp_path, ["--discovery", "--local-gpu"])
    assert not list(tmp_path.iterdir())


def test_no_chat_for_discovery_desktop_even_when_available(disc):
    settings, engine, account, _ = disc
    settings.desktop_discovery_only = True
    profile = make_profile(settings, engine, account)
    run_id, _ = run_now(settings, engine, account, profile["id"],
                        runner_factory=lambda: pytest.fail("A search session cannot invoke the chat provider"))
    run = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)[0]
    assert run["state"] == "COMPLETED" and run["counts"]
    assert not rows(engine, AICall)


def test_absent_or_invalid_speech_files_do_not_trigger_download(migrated, tmp_path, monkeypatch):
    monkeypatch.setattr(prepare_model, "prepare_from_hub", lambda *a, **k: pytest.fail("No download"))
    _, target = desktop._speech_location(migrated)
    for source in (None, tmp_path):
        with pytest.raises(AsrError):
            desktop.prepare_speech(migrated, source)
        assert not target.exists()
