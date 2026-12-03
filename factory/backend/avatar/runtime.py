"""Pin the exact locally authorised Mark skin-only package."""
from __future__ import annotations

import hashlib
from pathlib import Path

from factory.backend.core.atomic import sha256_file

REVISION = "5451728e07378df93b04523279e134a9993ae71b"
RIG = "mira/1"
PROFILES = {"standard": (540, 960, 30), "economy": (360, 640, 15)}
STAGE = "avatar.mark.generate"
VRAM_MB = 1000  # Admission headroom. It is not a forecast of per-process usage.
FILES = {
    "bs_skin.npz": (39182291, "95fbe12499271a9c1ca0d718262fad76d6218f026a450d07006c6b70bc001cc5"),
    "bs_skin_config.json": (4944, "8692be1ea81720800d042e4985b5952bb0be3b76794f29edf0de4f9dd9c07a40"),
    "model_data.npz": (203797682, "03790f24942ec26796ce101c2e238eb7ff5c1bb94a6c14a840ffcd530d3a301e"),
    "network.onnx": (75751144, "dcd16d3b1affb090d4da1ba88791faa6bcd755f97c853b3b667abad9be15cb4b"),
    "network_info.json": (1015, "10423b97032e6f213d0d4d886a693723b74bc616e9fcb27fe52c1f14b1cd3f73"),
}


def verify_model(directory: Path | None, *, hashes: bool) -> None:
    if directory is None or not directory.is_absolute() or directory.resolve() != directory:
        raise ValueError("AVATAR_MODEL_MISSING")
    for name, (size, sha) in FILES.items():
        path = directory / name
        if not path.is_file():
            raise ValueError("AVATAR_MODEL_MISSING")
        if path.resolve() != path or path.stat().st_size != size or (hashes and sha256_file(path) != sha):
            raise ValueError("AVATAR_MODEL_CHANGED")


def verify_python(path: Path | None, sha: str | None, *, hashes: bool) -> Path:
    if path is None or not sha or not path.is_absolute() or not path.is_file() or path.resolve() != path:
        raise ValueError("AVATAR_RUNTIME_REQUIRED")
    if len(sha) != 64 or (hashes and sha256_file(path) != sha):
        raise ValueError("AVATAR_RUNTIME_CHANGED")
    return path


def code_digest() -> str:
    directory = Path(__file__).parent
    records = (f"{name}:{sha256_file(directory / name)}" for name in ("audio.py", "execute.py", "rig.py", "runtime.py"))
    return hashlib.sha256("\n".join(records).encode()).hexdigest()
