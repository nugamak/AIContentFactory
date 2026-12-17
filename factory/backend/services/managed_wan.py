"""Own one loopback ComfyUI process inside an existing Daily GPU lease on Windows."""

import json
import os
import socket
import subprocess
from contextlib import contextmanager
from time import monotonic

import psutil

from factory import local_cycle as cycle
from factory.backend.core import comfy_wire
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.workers import jobobject
from factory.backend.workers.context import ResourceUnavailable


def _owns_port(proc, port):
    if proc.poll() is not None:
        return False
    try:
        # Windows venv python.exe may be a redirector with a single real interpreter child.
        parent = psutil.Process(proc.pid)
        for process in [parent, *parent.children()]:
            for conn in process.net_connections(kind="tcp"):
                if conn.status == psutil.CONN_LISTEN and conn.laddr == ("127.0.0.1", port):
                    return True
    except psutil.Error:
        return False
    return False


def _environment(root):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        # Torch uses getpass.getuser() for its cache. Without USERNAME it imports Unix-only pwd.
        "SYSTEMROOT", "WINDIR", "USERNAME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "PATH",
        "HOMEDRIVE", "HOMEPATH", "COMSPEC", "PROGRAMDATA", "PROGRAMFILES", "CUDA_VISIBLE_DEVICES",
    }}
    return dict(env, PYTHONPATH=str(root / cycle.COMFY / "cuda-overlay"), PYTHONUTF8="1",
                PYTHONNOUSERSITE="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")


def _command(ctx, root):
    workspace = ctx.attempt_dir / "wan"
    workspace.mkdir(exist_ok=True)
    # Keep outputs across lease changes so a lost history can still recover the UUID-bound file.
    output = ctx.temp_dir / "wan-output"
    output.mkdir(exist_ok=True)
    web = workspace / "web"
    web.mkdir(exist_ok=True)
    config = workspace / "paths.yaml"
    config.write_text(json.dumps({"factory": {
        "diffusion_models": (root / cycle.STORE).as_posix(), "text_encoders": (root / cycle.STORE).as_posix(),
        "vae": (root / cycle.VAE).as_posix(), "custom_nodes": (root / cycle.NODES).as_posix(),
        "is_default": True,
    }}), encoding="utf-8")
    return [str(root / cycle.PYTHON), "-s", "-B", str(root / cycle.APP / "main.py"),
            "--listen", "127.0.0.1", "--port", str(cycle.PORT), "--offline", "--disable-auto-launch",
            "--base-directory", str(workspace), "--output-directory", str(output),
            "--front-end-root", str(web), "--disable-all-custom-nodes", "--whitelist-custom-nodes", "GGUF",
            "--extra-model-paths-config", str(config)]


# First launch may load Torch and the GGUF extension from a cold Windows cache.
# This bound ends before any input upload or /prompt submission.
STARTUP_SECONDS = 300


def _await_listener(ctx, proc):
    deadline = monotonic() + STARTUP_SECONDS
    ctx.report_progress(deadline_in_s=STARTUP_SECONDS + 15)
    while True:
        ctx.check_cancelled()
        if proc.poll() is not None:
            raise PermanentJobError("COMFY_LOCAL_START_FAILED")
        if monotonic() >= deadline:
            raise PermanentJobError("COMFY_LOCAL_START_TIMEOUT")
        if _owns_port(proc, cycle.PORT):
            ctx.check_cancelled()
            ctx.report_progress(deadline_in_s=120)
            return
        ctx.wait(0.5)


@contextmanager
def _server(ctx, root):
    try:
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            test.bind(("127.0.0.1", cycle.PORT))
    except OSError:
        raise ResourceUnavailable("COMFY_SERVICE_BUSY") from None
    container = jobobject.create_container()
    proc = None
    try:
        with (ctx.attempt_dir / "wan.log").open("ab") as log:
            proc = subprocess.Popen(_command(ctx, root), cwd=root / cycle.APP, env=_environment(root),
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    **container.popen_kwargs())
            container.add(proc)
            _await_listener(ctx, proc)
            yield proc
    finally:
        container.close()
        if proc is not None:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


@contextmanager
def session(ctx, lock, required_mb):
    if required_mb and (lock.gpu is None or lock.gpu.free_mb < required_mb):
        raise ResourceUnavailable("COMFY_WAITING_FOR_VRAM")
    settings = ctx.settings
    if not settings.desktop_cycle_sha:
        with comfy_wire.Comfy(settings.comfy_local_port) as client:
            yield client
        return
    if os.name != "nt" or settings.comfy_local_port != cycle.PORT:
        raise PermanentJobError("COMFY_CONFIGURATION_CHANGED")
    ctx.report_progress(deadline_in_s=120)
    last = monotonic()

    def checked_chunk():
        # Called by the pinned-file reader after an actual read, never by a timer.
        nonlocal last
        ctx.check_cancelled()
        now = monotonic()
        if now - last >= 20:
            ctx.report_progress(deadline_in_s=120)
            last = now

    try:
        root, expected = cycle.read_profile(settings.project_root, settings.desktop_cycle_sha)
        cycle.check_files(root, checked_chunk)
        if cycle.code_digest(root, checked_chunk) != expected:
            raise ValueError("LOCAL_CYCLE_CODE")
    except (ValueError, KeyError, OSError):
        raise PermanentJobError("COMFY_LOCAL_FILES_CHANGED") from None
    ctx.check_cancelled()
    ctx.report_progress(deadline_in_s=120)
    with _server(ctx, root) as proc, comfy_wire.Comfy(cycle.PORT) as client:
        def require_owner(_):
            if not _owns_port(proc, cycle.PORT):
                raise comfy_wire.Unavailable()

        client.client.event_hooks["request"].append(require_owner)
        yield client
