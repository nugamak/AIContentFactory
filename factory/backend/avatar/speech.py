"""Use the saved character revision's speech profile to produce local PCM."""

import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from factory.backend.avatar import piper_speech, service
from factory.backend.avatar.audio import MAX_WAV_BYTES, AudioTooLong, pcm
from factory.backend.avatar.speech_paths import local_speech_file
from factory.backend.core.atomic import sha256_file
from factory.backend.creative.contracts import VoiceProfile
from factory.backend.settings import Settings

_VOICES: dict[VoiceProfile, str] = {"espeak-ru/1": "ru", "espeak-en-us/1": "en-us"}


class LineOverrun(service.AvatarError):
    """Keep the original API error while allowing a bounded local pacing retry."""


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: UUID
    character_version: int = Field(ge=1)
    seconds: Literal[5, 15]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


def executable(settings: Settings) -> Path:
    path = settings.avatar_espeak_bin
    expected = settings.avatar_espeak_sha256 or ""
    if path is None or not path.is_absolute() or not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise service.AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    if (os.name == "nt" and path.suffix.lower() != ".exe") or not local_speech_file(path):
        raise service.AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    return path


def available(settings: Settings) -> bool:
    try:
        executable(settings)
    except (OSError, service.AvatarError):
        return False
    return True


def configured_profiles(settings: Settings) -> list[str]:
    profiles = list(_VOICES) if available(settings) else []
    for profile in piper_speech.VOICES:
        try:
            piper_speech.paths(settings, profile)
        except (OSError, service.AvatarError):
            continue
        profiles.append(profile)
    return profiles


def _espeak(settings: Settings, profile: VoiceProfile, text: str, output: Path) -> None:
    path = executable(settings)
    if sha256_file(path) != settings.avatar_espeak_sha256:
        raise service.AvatarError("AVATAR_TTS_RUNTIME_CHANGED", 503)
    data_root = settings.avatar_espeak_data_root
    if data_root is None and (path.parent / "espeak-ng-data").is_dir():
        data_root = path.parent
    if data_root is not None and (not data_root.is_absolute() or not (data_root / "espeak-ng-data").is_dir()):
        raise service.AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    data_args = [f"--path={data_root}"] if data_root else []
    subprocess.run([str(path), *data_args, "--stdin", "-b", "1", "-v", _VOICES[profile],
                    "-s", "165", "-p", "50", "-w", output.name],
                   input=text.encode("utf-8"), cwd=output.parent, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=15)


def synthesize(settings: Settings, profile: VoiceProfile, text: str, seconds: int, *,
               recipe: str | None = None) -> bytes:
    if recipe is not None and profile not in piper_speech.VOICES:
        raise service.AvatarError("AVATAR_TTS_UNCONFIGURED", 422)
    if not any(char.isalnum() for char in text) or "\0" in text:
        raise service.AvatarError("AVATAR_TTS_TEXT_INVALID", 422)
    try:
        with TemporaryDirectory(prefix="factory-speech-") as directory:
            output = Path(directory) / "speech.wav"
            if profile in piper_speech.VOICES:
                piper_speech.render(settings, profile, text, output, recipe=recipe)
            else:
                _espeak(settings, profile, text, output)
            with output.open("rb") as wav:
                data = wav.read(MAX_WAV_BYTES + 1)
    except UnicodeEncodeError as exc:
        raise service.AvatarError("AVATAR_TTS_TEXT_INVALID", 422) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise service.AvatarError("AVATAR_TTS_FAILED", 503) from exc

    try:
        samples, _, _ = pcm(data, seconds)
        if not any(samples):
            raise ValueError("No speech samples")
    except AudioTooLong as exc:
        raise LineOverrun("AVATAR_TTS_WAV_INVALID", 422) from exc
    except ValueError as exc:
        raise service.AvatarError("AVATAR_TTS_WAV_INVALID", 422) from exc
    return data


def for_character(engine, settings: Settings, account, request: SpeechRequest) -> bytes:
    with engine.connect() as conn:
        row = service.character_revision(conn, account, str(request.character_id), request.character_version)
        profile = row["payload"].get("avatar_voice")
    if not isinstance(profile, str) or (profile not in _VOICES and profile not in piper_speech.VOICES):
        raise service.AvatarError("AVATAR_TTS_PROFILE_REQUIRED", 422)
    return synthesize(settings, profile, request.text, request.seconds)
