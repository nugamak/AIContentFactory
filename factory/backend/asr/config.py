"""``configs/asr.toml``: profiles, model pins and every output-affecting ASR parameter (S1 plan §20.1, G12, AR-1, AR-2).

Strict models (unknown keys refused). ``identity()`` is the output-affecting part that joins the transcript
producer identity (G8); [limits], VRAM estimates and the model file list are deliberately not in it.
"""

from __future__ import annotations

import re
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from factory.backend.asr.types import DecodeOptions

CONFIG_NAME = "asr.toml"
PROFILE_NAME_RE = r"^[A-Z0-9_]{1,40}$"
# The one canonical syntax of a model role. A role becomes a directory name under the models root
# (models.model_dir), so it is a single plain path component: no separators, dots, drive letters or UNC.
MODEL_ROLE_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,31}$"
_MODEL_ROLE_RE = re.compile(MODEL_ROLE_PATTERN)


def is_model_role(value: object) -> bool:
    """True only for a str that matches MODEL_ROLE_PATTERN in full (a trailing newline does not)."""
    return isinstance(value, str) and _MODEL_ROLE_RE.fullmatch(value) is not None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Decode(Strict):
    word_timestamps: bool
    vad_filter: bool
    beam_size: int = Field(ge=1, le=10)
    best_of: int = Field(ge=1, le=10)
    patience: float = Field(gt=0.0)
    temperatures: tuple[float, ...] = Field(min_length=1, max_length=10)
    condition_on_previous_text: bool
    prompt_reset_on_temperature: float = Field(ge=0.0, le=1.0)
    no_speech_threshold: float = Field(ge=0.0, le=1.0)
    log_prob_threshold: float = Field(le=0.0)
    compression_ratio_threshold: float = Field(gt=0.0)
    seed: int = Field(ge=0, le=2**31 - 1)

    @field_validator("temperatures")
    @classmethod
    def _ladder(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if any(not 0.0 <= t <= 1.0 for t in value) or list(value) != sorted(value):
            raise ValueError("temperatures must be an increasing ladder within 0..1")
        return value


class Vad(Strict):
    threshold: float = Field(gt=0.0, lt=1.0)
    min_speech_duration_ms: int = Field(ge=0)
    min_silence_duration_ms: int = Field(ge=0)
    max_speech_duration_s: float = Field(gt=0)
    speech_pad_ms: int = Field(ge=0)


class G12(Strict):
    min_speech_ms: int = Field(ge=0)
    min_uncovered_ms: int = Field(ge=0)
    coverage_threshold: float = Field(gt=0.0, le=1.0)
    padding_ms: int = Field(ge=0)
    max_attempts: int = Field(ge=0, le=100)
    max_extra_wall_s: float = Field(ge=0.0)


class Ar1(Strict):
    min_word_ms: int = Field(ge=0, le=1000)


class Hallucination(Strict):
    phrases: tuple[str, ...]
    tail_window_s: float = Field(ge=0.0)
    tail_max_duration_s: float = Field(ge=0.0)
    tail_max_word_probability: float = Field(ge=0.0, le=1.0)


class Language(Strict):
    min_probability: float = Field(ge=0.0, le=1.0)
    detection_threshold: float = Field(ge=0.0, le=1.0)
    detection_segments: int = Field(ge=1, le=10)


class Limits(Strict):
    max_redirects_per_run: int = Field(ge=0, le=10)
    gpu_probe_ttl_s: float = Field(gt=0.0)


class Defaults(Strict):
    gpu: str
    cpu: str
    probe: str                  # the GPU profile whose model the readiness probe loads and runs once (S1.2c)


class Profile(Strict):
    model: str
    device: Literal["GPU", "CPU"]
    compute_type: str
    est_vram_mb: int | None = Field(default=None, ge=0)
    fallback: str | None = None

    @field_validator("model")
    @classmethod
    def _model_is_a_role(cls, value: str) -> str:
        if not is_model_role(value):
            raise ValueError(f"model {value!r} is not a valid model role ({MODEL_ROLE_PATTERN})")
        return value


class ModelFile(Strict):
    size_bytes: int | None = Field(default=None, ge=1)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class ModelPin(Strict):
    repo: str = Field(pattern=r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    license: str
    files: dict[str, ModelFile] = Field(default_factory=dict)

    @property
    def complete(self) -> bool:
        """Pinned means every listed file has a size and a sha256 (AR-2). An empty list is never complete."""
        return bool(self.files) and all(f.size_bytes and f.sha256 for f in self.files.values())


class AsrConfig(Strict):
    version: str = Field(min_length=1, max_length=40)
    decode: Decode
    vad: Vad
    g12: G12
    ar1: Ar1
    hallucination: Hallucination
    language: Language
    limits: Limits
    defaults: Defaults
    profiles: dict[str, Profile]
    models: dict[str, ModelPin]

    @model_validator(mode="after")
    def _consistent(self) -> AsrConfig:
        for role in self.models:
            if not is_model_role(role):
                raise ValueError(f"models.{role!r}: not a valid model role ({MODEL_ROLE_PATTERN})")
        for name, profile in self.profiles.items():
            if profile.model not in self.models:
                raise ValueError(f"profile {name}: unknown model {profile.model!r}")
            if profile.fallback is not None and profile.fallback not in self.profiles:
                raise ValueError(f"profile {name}: unknown fallback {profile.fallback!r}")
            if profile.device == "GPU" and profile.est_vram_mb is None:
                raise ValueError(f"profile {name}: a GPU profile needs est_vram_mb")
        for role, wanted in (("gpu", "GPU"), ("cpu", "CPU"), ("probe", "GPU")):
            named = getattr(self.defaults, role)
            if named not in self.profiles or self.profiles[named].device != wanted:
                raise ValueError(f"defaults.{role}: {named!r} is not a {wanted} profile")
        for name in self.profiles:                       # the fallback chain must end, never loop
            seen, current = set(), name
            while current is not None:
                if current in seen:
                    raise ValueError(f"profile {name}: the fallback chain loops")
                seen.add(current)
                current = self.profiles[current].fallback
        return self

    # -- accessors ------------------------------------------------------------------------------
    def profile(self, name: str) -> Profile:
        try:
            return self.profiles[name]
        except KeyError:
            raise ValueError(f"unknown ASR profile {name!r}") from None

    def decode_options(self) -> DecodeOptions:
        d, v = self.decode, self.vad
        return DecodeOptions(
            beam_size=d.beam_size, word_timestamps=d.word_timestamps, vad_filter=d.vad_filter,
            min_silence_duration_ms=v.min_silence_duration_ms, max_speech_duration_s=v.max_speech_duration_s,
            no_speech_threshold=d.no_speech_threshold, log_prob_threshold=d.log_prob_threshold,
            compression_ratio_threshold=d.compression_ratio_threshold, best_of=d.best_of, patience=d.patience,
            temperatures=d.temperatures, condition_on_previous_text=d.condition_on_previous_text,
            prompt_reset_on_temperature=d.prompt_reset_on_temperature, vad_threshold=v.threshold,
            vad_min_speech_duration_ms=v.min_speech_duration_ms, vad_speech_pad_ms=v.speech_pad_ms,
            language_detection_threshold=self.language.detection_threshold,
            language_detection_segments=self.language.detection_segments)

    def identity(self) -> dict[str, Any]:
        """Every parameter that can change the transcript output, as plain JSON (G8)."""
        return {
            "config_version": self.version,
            "decode": self.decode.model_dump(), "vad": self.vad.model_dump(), "g12": self.g12.model_dump(),
            "ar1": self.ar1.model_dump(),
            "hallucination": {**self.hallucination.model_dump(), "phrases": list(self.hallucination.phrases)},
            "language": self.language.model_dump(),
        }


def load_asr_config(path: Path) -> AsrConfig:
    with path.open("rb") as fh:
        return AsrConfig.model_validate(tomllib.load(fh))


@lru_cache(maxsize=4)
def asr_config(configs_dir: Path) -> AsrConfig:
    return load_asr_config(Path(configs_dir) / CONFIG_NAME)
