"""CPU speech via the operator's standalone Piper CLI and two fixed ONNX releases."""
import os
import re
from pathlib import Path
from threading import Lock

from factory.backend.avatar.service import AvatarError
from factory.backend.avatar.speech_paths import local_speech_file
from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.settings import Settings

# Profiles pin both the neural weights and the adjacent phoneme/configuration file.
VOICES = {
    "piper-denis-ru/1": ("ru_RU-denis-medium", "879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841",
                         "5891b94580ae739a8cdc5d17591db6800333f85164d13599aca893883d99b9eb"),
    "piper-joe-en-us/1": ("en_US-joe-medium", "abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2",
                          "9b91a652090ffa8a49e36569afa9acc8ead2b3a22a950e8e6ca11914f3e85d56"),
}
_slot = Lock()


def paths(settings: Settings, profile: str) -> tuple[Path, Path, Path]:
    exe, folder = settings.avatar_piper_bin, settings.avatar_piper_models
    if (exe is None or not exe.is_absolute() or (os.name == "nt" and exe.suffix.lower() != ".exe")
            or not re.fullmatch(r"[a-f0-9]{64}", settings.avatar_piper_sha256 or "")
            or folder is None or not folder.is_absolute()):
        raise AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    stem = VOICES[profile][0]
    model, config = folder / (stem + ".onnx"), folder / (stem + ".onnx.json")
    if not all(local_speech_file(p) for p in (exe, model, config)):
        raise AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    return exe, model, config


def verified_paths(settings: Settings, profile: str) -> tuple[Path, Path, Path]:
    exe, model, config = paths(settings, profile)
    _, model_sha, config_sha = VOICES[profile]
    if (sha256_file(exe), sha256_file(model), sha256_file(config)) != (
            settings.avatar_piper_sha256, model_sha, config_sha):
        raise AvatarError("AVATAR_TTS_RUNTIME_CHANGED", 503)
    return exe, model, config


STABLE_LINE = "piper-denis-stable/1"


def render(settings: Settings, profile: str, text: str, output: Path, *, recipe: str | None = None) -> None:
    if not _slot.acquire(blocking=False):
        raise AvatarError("AVATAR_TTS_BUSY", 409)
    try:
        exe, model, _ = verified_paths(settings, profile)
        # A UTF-8 input file avoids Windows console encoding and keeps speech out of process arguments.
        source = output.with_name("line.txt")
        source.write_text(text, encoding="utf-8")
        args = ["--model", str(model), "--input-file", source.name, "--output-file", output.name]
        if recipe is not None:
            if recipe != STABLE_LINE or profile != "piper-denis-ru/1":
                raise AvatarError("AVATAR_TTS_UNCONFIGURED", 422)
            # Fixed phoneme durations and noise. Leave headroom for resampling and AAC.
            args.extend(["--noise-scale", "0", "--noise-w-scale", "0", "--volume", "0.60"])
        result = ffmpeg.run(exe, args, cwd=output.parent, timeout=45)
        if not result.ok:
            raise AvatarError("AVATAR_TTS_FAILED", 503)
    finally:
        _slot.release()
