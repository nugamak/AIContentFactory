"""An explicit, pinned local kit must never silently become an external endpoint."""

import hashlib
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest

from factory import desktop, local_cycle as cycle
from factory.backend.services import daily_tools, managed_wan
from factory.backend.workers.context import ResourceUnavailable


@pytest.fixture
def kit(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    root = home / "providers"
    app = home / "app"
    (app / cycle.MANIFEST).parent.mkdir(parents=True)
    (app / "portable-v1").touch()
    weight = cycle.STORE / "test.gguf"
    monkeypatch.setattr(cycle, "WEIGHTS", {weight: (4, hashlib.sha256(b"test").hexdigest())})
    monkeypatch.setattr(cycle, "PIPER_SHA", hashlib.sha256(b"test").hexdigest())
    for item in (weight, cycle.PIPER, cycle.PYTHON, cycle.APP / "main.py", cycle.NODES / "GGUF/__init__.py",
                 cycle.COMFY / "env/pyvenv.cfg", cycle.COMFY / "cuda-overlay/torch/__init__.py"):
        path = root / item
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test")
    raw = cycle.build_profile(root)
    assert str(home).encode() not in raw
    (app / cycle.MANIFEST).write_bytes(raw)
    return app, root, hashlib.sha256(raw).hexdigest()


def test_explicit_cycle_never_enables_publication_or_inherits_a_profile(kit, monkeypatch):
    app, root, sha = kit
    monkeypatch.setenv("FACTORY_DESKTOP_CYCLE_SHA", sha)
    monkeypatch.setenv("FACTORY_COMFY_LOCAL_PORT", "8188")
    assert desktop.session_settings(app, []).desktop_cycle_sha is None
    assert desktop.session_settings(app, ["--local-gpu"]).comfy_local_port is None
    assert desktop.session_settings(app, ["--local-gpu", "8188"]).desktop_cycle_sha is None
    with pytest.raises(ValueError):
        desktop.session_settings(app, ["--local-cycle", "0" * 64])
    s = desktop.session_settings(app, ["--local-cycle", sha])
    assert s.gpu_enabled and s.comfy_local_port == cycle.PORT and s.desktop_cycle_sha == sha
    assert not (s.net_workers or s.pub_workers or s.ai_workers or s.socpublic_enabled)
    assert s.avatar_piper_bin == root / cycle.PIPER and s.avatar_piper_models == root / cycle.VOICES
    monkeypatch.setattr(managed_wan.comfy_wire, "Comfy", lambda _: pytest.fail("No network during preflight"))
    assert daily_tools.inspect_task(s, "video")["state"] == "LOCAL_ON_DEMAND"
    (app / cycle.MANIFEST).write_bytes(b"{}")
    assert daily_tools.inspect_task(s, "video")["state"] == "CHANGED"


def test_meta_session_is_explicit_and_cannot_enable_other_network_stages(kit, monkeypatch):
    from factory.backend.workers.supervisor import worker_env

    app, _, _ = kit
    monkeypatch.setenv("FACTORY_META_VIDEO_SESSION", "true")
    for args in ([], ["--discovery"], ["--replicate"]):
        ordinary = desktop.session_settings(app, args)
        assert not ordinary.meta_video_session and worker_env(ordinary)["FACTORY_META_VIDEO_SESSION"] == "false"
    session = desktop.session_settings(app, ["--muse-video"])
    assert session.meta_video_session and worker_env(session)["FACTORY_META_VIDEO_SESSION"] == "true"
    assert session.net_workers == 1 and not session.pub_workers and not session.gpu_enabled
    assert not (session.desktop_discovery_only or session.desktop_replicate_only or session.media_generation_enabled)
    with pytest.raises(ValueError):
        desktop.session_settings(app, ["--muse-video", "--replicate"])


def test_combined_session_is_explicit_and_never_grants_live_publication(kit, monkeypatch):
    from factory.backend.workers.supervisor import worker_env

    app, _, sha = kit
    for name in ("DESKTOP_SOCIAL_MOCK_ONLY", "MEDIA_GENERATION_ENABLED", "DESKTOP_REPLICATE_ONLY"):
        monkeypatch.setenv("FACTORY_" + name, "true")
    monkeypatch.setenv("FACTORY_PUB_WORKERS", "1")
    for args in ([], ["--discovery"], ["--replicate"], ["--local-cycle", sha]):
        ordinary = desktop.session_settings(app, args)
        assert not ordinary.pub_workers and not ordinary.desktop_social_mock_only
        assert not ordinary.media_generation_enabled
    with pytest.raises(ValueError):
        desktop.autopilot_settings(app, discovery=False, cycle_sha=None, social_mock=False)
    with pytest.raises(ValueError):
        desktop.autopilot_settings(app, discovery=True, cycle_sha="0" * 64, social_mock=True)
    enabled = desktop.autopilot_settings(app, discovery=True, cycle_sha=sha, social_mock=True)
    assert enabled.gpu_enabled and enabled.desktop_cycle_sha == sha
    assert enabled.net_workers == enabled.pub_workers == enabled.cpu_workers == 1
    assert enabled.desktop_discovery_only and enabled.desktop_social_mock_only
    assert not (enabled.media_generation_enabled or enabled.desktop_replicate_only or enabled.ai_workers)
    env = worker_env(enabled)
    assert all(env["FACTORY_" + k] == v for k, v in (
        ("DESKTOP_SOCIAL_MOCK_ONLY", "true"), ("DESKTOP_DISCOVERY_ONLY", "true"),
        ("MEDIA_GENERATION_ENABLED", "false"), ("DESKTOP_REPLICATE_ONLY", "false")))
    only = desktop.autopilot_settings(app, discovery=False, cycle_sha=None, social_mock=True)
    assert only.desktop_social_mock_only and only.pub_workers == 1
    assert not (only.net_workers or only.ai_workers or only.gpu_enabled or only.media_generation_enabled)


def test_recheck_before_inference_includes_equal_size_replacement_and_extra_nodes(kit):
    app, root, sha = kit
    _, code = cycle.read_profile(app, sha)
    cycle.check_files(root, lambda: None)
    (root / next(iter(cycle.WEIGHTS))).write_bytes(b"xxxx")
    with pytest.raises(ValueError, match="LOCAL_CYCLE_WEIGHTS"):
        cycle.check_files(root, lambda: None)
    (root / cycle.NODES / "GGUF/extra.py").write_bytes(b"")
    assert cycle.code_digest(root, lambda: None) != code
    (root / cycle.APP / "extra_model_paths.yaml").touch()
    with pytest.raises(ValueError, match="EXTRA_PATHS"):
        cycle.check_files(root)


def test_managed_command_scopes_outputs_and_filters_credentials(kit, tmp_path, monkeypatch):
    _, root, _ = kit
    monkeypatch.setenv("FACTORY_SECRET", "test")
    monkeypatch.setenv("HF_TOKEN", "test")
    monkeypatch.setenv("USERNAME", "local-test-user")
    env = managed_wan._environment(root)
    assert env["USERNAME"] == "local-test-user"
    assert "FACTORY_SECRET" not in env and "HF_TOKEN" not in env and env["HF_HUB_OFFLINE"] == "1"
    outputs, configs = [], []
    for attempt in ("first", "replacement"):
        ctx = SimpleNamespace(temp_dir=tmp_path, attempt_dir=tmp_path / attempt)
        ctx.attempt_dir.mkdir()
        args = managed_wan._command(ctx, root)
        assert args[args.index("--listen") + 1] == "127.0.0.1" and "--offline" in args
        assert "--disable-all-custom-nodes" in args and args[args.index("--whitelist-custom-nodes")+1] == "GGUF"
        outputs.append(args[args.index("--output-directory")+1])
        configs.append(args[args.index("--extra-model-paths-config")+1])
    assert outputs[0] == outputs[1] and configs[0] != configs[1]


def test_managed_gpu_admission_precedes_start():
    with pytest.raises(ResourceUnavailable, match="COMFY_WAITING_FOR_VRAM"):
        with managed_wan.session(None, SimpleNamespace(gpu=SimpleNamespace(free_mb=3839)), 3840):
            pytest.fail("Must not start")


@pytest.mark.skipif(not hasattr(socket, "SO_EXCLUSIVEADDRUSE"), reason="Windows desktop")
def test_occupied_port_never_reuses_foreign_server(monkeypatch):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        monkeypatch.setattr(cycle, "PORT", other.getsockname()[1])
        with pytest.raises(ResourceUnavailable, match="COMFY_SERVICE_BUSY"):
            with managed_wan._server(None, None):
                pytest.fail("Must not use an already running ComfyUI")


def test_probe_respects_read_only_interpreter(monkeypatch):
    import sys
    from factory.backend.workers import gpu_probe

    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    assert gpu_probe.child_command()[1:] == ["-B", "-m", gpu_probe.CHILD_MODULE]
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    assert gpu_probe.child_command()[1:] == ["-m", gpu_probe.CHILD_MODULE]


@pytest.mark.parametrize("event", ["slow", "exit", "timeout", "cancel"])
def test_wan_listener_wait_is_finite_owned_and_cancellable(event, monkeypatch):
    from factory.backend.jobs.retry import PermanentJobError
    from factory.backend.workers.context import JobCancelled

    clock, reports = [0.0], []
    proc = SimpleNamespace(poll=lambda: 1 if event == "exit" and clock[0] >= 1 else None)

    def check():
        if event == "cancel" and clock[0] >= 2:
            raise JobCancelled("operator stopped the job")

    def ready(child, port):
        assert child is proc and port == cycle.PORT
        return event == "slow" and clock[0] >= 135

    monkeypatch.setattr(managed_wan, "monotonic", lambda: clock[0])
    monkeypatch.setattr(managed_wan, "_owns_port", ready)
    ctx = SimpleNamespace(check_cancelled=check, wait=lambda s: clock.__setitem__(0, clock[0]+s),
                          report_progress=lambda **kw: reports.append(kw["deadline_in_s"]))
    if event == "slow":
        managed_wan._await_listener(ctx, proc)
        assert clock[0] == 135 and reports == [managed_wan.STARTUP_SECONDS+15, 120]
    elif event == "cancel":
        with pytest.raises(JobCancelled):
            managed_wan._await_listener(ctx, proc)
        assert clock[0] == 2
    else:
        code = "COMFY_LOCAL_START_FAILED" if event == "exit" else "COMFY_LOCAL_START_TIMEOUT"
        with pytest.raises(PermanentJobError, match=code):
            managed_wan._await_listener(ctx, proc)
        assert clock[0] == (1 if event == "exit" else managed_wan.STARTUP_SECONDS)
