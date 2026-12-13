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
