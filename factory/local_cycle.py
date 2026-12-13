"""Private Windows kit for an already provisioned machine. Never install or search for providers."""

import hashlib
import json
import os
import re
from pathlib import Path

PORT = 18324
MANIFEST = "tools/local-cycle.json"
COMFY = Path("oss-comfy-service")
APP = COMFY / "ComfyUI-9e7bef501473f86a55fa6a2a6b8eb651e0f1ceac"
NODES = COMFY / "generation/extensions"
PYTHON = COMFY / "env/Scripts/python.exe"
PIPER = Path("oss-piper-service/Scripts/piper.exe")
PIPER_SHA = "4f33a049183acf73d7cf66d5ab3db775bda05eb646f80d337645a8f227131161"
VOICES = Path("oss-audio-trial/piper-native-windows/models")
STORE = Path("vace-gguf-trial/store")
VAE = COMFY / "generation/vae"
WEIGHTS = {
    STORE / "transformer-Q4_K-comfy.gguf":
        (1220689952, "39593885604490f345add4b75f5983723a140543e335f76e670f22f2659b8010"),
    STORE / "umt5-xxl-encoder-Q4_K_S.gguf":
        (3497596768, "4a3176f32fd70c0a335b4419fcbf8c86cc875e23498c0fc06f5b4aa0930889e0"),
    VAE / "wan_2.1_vae.safetensors":
        (253815318, "2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b"),
}


def local(path):
    if not path.is_absolute() or path.as_posix().startswith("//") or ".." in path.parts:
        raise ValueError("LOCAL_CYCLE_PATH")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
            raise ValueError("LOCAL_CYCLE_DRIVE")
    if path.resolve(strict=True) != path:
        raise ValueError("LOCAL_CYCLE_LINK")
    return path


def digest(path, check):
    h = hashlib.sha256()
    with local(path).open("rb") as stream:
        while chunk := stream.read(4 << 20):
            check()
            h.update(chunk)
    return h.hexdigest()


def overlay(root, check):
    # The reviewed CUDA overlay uses junctions to an existing local Torch installation.
    # Pin every link target and package entry point without exporting machine paths.
    rows = []
    for package in sorted(local(root / COMFY / "cuda-overlay").iterdir()):
        target = local(package.resolve(strict=True))
        if not target.is_dir() or target.name != package.name:
            raise ValueError("LOCAL_CYCLE_OVERLAY")
        entry = target / ("METADATA" if target.name.endswith(".dist-info") else "__init__.py")
        rows.append((str(target), digest(entry, check)))
    return rows


def code_digest(root, check):
    # The Python distributions and CUDA installations are trusted machine prerequisites.
    # Pin the runner, its environment binding and the actual application and GGUF node code.
    files = [root / PYTHON, root / COMFY / "env/pyvenv.cfg"]
    for folder in (APP, NODES / "GGUF"):
        files.extend(sorted(local(root / folder).rglob("*.py")))
    return hashlib.sha256(json.dumps(overlay(root, check) + [
        [f.relative_to(root).as_posix(), digest(f, check)] for f in files
    ]).encode()).hexdigest()


def check_files(root, check=None):
    if (root / APP / "extra_model_paths.yaml").exists():
        raise ValueError("LOCAL_CYCLE_EXTRA_PATHS")
    for item in (APP / "main.py", PYTHON, NODES / "GGUF/__init__.py"):
        if not local(root / item).is_file():
            raise ValueError("LOCAL_CYCLE_MISSING")
    for item, (size, sha) in WEIGHTS.items():
        path = local(root / item)
        if path.stat().st_size != size or (check and digest(path, check) != sha):
            raise ValueError("LOCAL_CYCLE_WEIGHTS")


def build_profile(root):
    # Called only by the packager for an independently reviewed installation.
    base = local(root).relative_to(Path.home())
    if not base.parts or digest(root / PIPER, lambda: None) != PIPER_SHA:
        raise ValueError("LOCAL_CYCLE_PIPER")
    check_files(root, lambda: None)
    return json.dumps({"base": base.as_posix(), "code": code_digest(root, lambda: None)}).encode()


def read_profile(app, expected):
    if not (app / "portable-v1").is_file() or not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("LOCAL_CYCLE_KIT")
    raw = local(app / MANIFEST).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("LOCAL_CYCLE_DIGEST")
    profile = json.loads(raw)
    base = Path(profile["base"])
    if not base.parts or base.anchor or ":" in str(base):
        raise ValueError("LOCAL_CYCLE_BASE")
    return local(Path.home() / base), profile["code"]
