"""The ASR backend boundary, the errors it raises and what the stage does about each (S1 plan §5.5, §7.4, G1).

``AsrBackend`` is all the stage knows about an engine. The faster-whisper implementation
(``asr.faster_whisper_backend``) imports its runtime lazily; tests use a stub that implements the same Protocol.
``classify_engine_error`` turns an exception from the engine into one of the errors below, by its type only
(DECISIONS S1.2c-B-ERRORS). ``next_action`` is the pure failure policy: it maps an error to FAIL (a fenced domain
outcome), RETRY (a transient job error) or REPIN (a fresh-generation move to the fallback profile).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from factory.backend.asr.config import AsrConfig
from factory.backend.asr.types import DecodeOptions, DetectedLanguage, Interval, Segment, SpanResult, TranscribeResult

# Domain outcome codes written to pipeline_runs.outcome_code (at most 32 characters).
MODEL_NOT_PINNED = "MODEL_NOT_PINNED"
MODEL_NOT_PREPARED = "MODEL_NOT_PREPARED"
MODEL_INVALID = "MODEL_INVALID"
ASR_RUNTIME_MISSING = "ASR_RUNTIME_MISSING"
MEDIA_CORRUPTED = "MEDIA_CORRUPTED"
MEDIA_UNSUPPORTED = "MEDIA_UNSUPPORTED"
ASR_FAILED = "ASR_FAILED"
ASR_OOM = "ASR_OOM"
ASR_STALLED = "ASR_STALLED"
NO_SPEECH_DETECTED = "NO_SPEECH_DETECTED"
LANGUAGE_DETECTION_FAILED = "LANGUAGE_DETECTION_FAILED"
ASR_AUDIO_UNAVAILABLE = "ASR_AUDIO_UNAVAILABLE"
GPU_DISABLED = "GPU_DISABLED"
RUN_CONFIG_INVALID = "RUN_CONFIG_INVALID"
REDIRECT_LIMIT = "REDIRECT_LIMIT"
ALL_CODES = (MODEL_NOT_PINNED, MODEL_NOT_PREPARED, MODEL_INVALID, ASR_RUNTIME_MISSING, MEDIA_CORRUPTED,
             MEDIA_UNSUPPORTED, ASR_FAILED, ASR_OOM, ASR_STALLED, NO_SPEECH_DETECTED, LANGUAGE_DETECTION_FAILED,
             ASR_AUDIO_UNAVAILABLE, GPU_DISABLED, RUN_CONFIG_INVALID, REDIRECT_LIMIT)

AudioSamples = Any   # a float32 mono 16 kHz array; the stage reads the prepared WAV with wave + numpy (S1.2c)


class AsrError(Exception):
    code = ASR_FAILED


class ModelNotPinned(AsrError):
    code = MODEL_NOT_PINNED


class ModelNotPrepared(AsrError):
    code = MODEL_NOT_PREPARED


class ModelInvalid(AsrError):
    code = MODEL_INVALID


class RuntimeMissing(AsrError):
    code = ASR_RUNTIME_MISSING


class MediaUnreadable(AsrError):
    code = MEDIA_CORRUPTED


class GpuUnusable(AsrError):
    """The GPU cannot be used for this job: the runtime is missing or untrusted, CUDA sees no device, or the
    engine failed on the GPU (after which this process makes no further GPU call)."""


class OutOfMemory(AsrError):
    code = ASR_OOM


class Stalled(AsrError):
    code = ASR_STALLED


class NoSpeech(AsrError):
    """No speech to transcribe: the VAD found none, or nothing was recognised (plan §7.4, a controlled outcome)."""

    code = NO_SPEECH_DETECTED


class LanguageUndetected(AsrError):
    """Automatic language detection was not confident enough and no language was configured (N12)."""

    code = LANGUAGE_DETECTION_FAILED


class AudioUnavailable(AsrError):
    """The prepared ASR_AUDIO is intact but not the format the stage reads (a prepare defect, not a lost file)."""

    code = ASR_AUDIO_UNAVAILABLE


class BackendFailure(AsrError):
    """Any other exception from model load, ``transcribe()`` or segment iteration (plan §7.4)."""


# Exceptions CTranslate2 raises from native code (pybind11 maps std::runtime_error and OS-level failures to these).
# On the GPU they mean the device or its runtime failed; the decision is made on the type, never on the message.
ENGINE_RUNTIME_ERRORS: tuple[type[BaseException], ...] = (RuntimeError, OSError, SystemError)


def classify_engine_error(error: Exception, *, device: str) -> AsrError:
    """The AsrError for an exception raised by the engine (DECISIONS S1.2c-B-ERRORS). Pure; by type only.

    MemoryError -> OutOfMemory; on the GPU, a native runtime error -> GpuUnusable; anything else -> BackendFailure.
    An AsrError passes through unchanged."""
    if isinstance(error, AsrError):
        return error
    detail = type(error).__name__
    if isinstance(error, MemoryError):
        return OutOfMemory(f"out of memory ({detail})")
    if device == "GPU" and isinstance(error, ENGINE_RUNTIME_ERRORS):
        return GpuUnusable(f"the engine failed on the GPU ({detail})")
    return BackendFailure(f"the engine failed ({detail}: {error})")


class AsrBackend(Protocol):
    """What the stage needs from an engine. Times are SOURCE microseconds; ``samples`` start at SOURCE 0."""

    def detect_speech(self, samples: AudioSamples, options: DecodeOptions) -> Sequence[Interval]:
        """Acoustic speech intervals from the bundled Silero VAD, with the same VAD options as the main pass."""

    def transcribe(self, samples: AudioSamples, options: DecodeOptions, *, language: str | None,
                   on_segment: Callable[[Segment], None],
                   on_language: Callable[[DetectedLanguage], None] | None = None) -> TranscribeResult:
        """Main pass. ``language=None`` detects. ``on_language`` is called once with the language before any
        segment is decoded (it may raise to stop); ``on_segment`` per finished segment (progress, cancel)."""

    def transcribe_span(self, samples: AudioSamples, span: Interval, options: DecodeOptions, *,
                        language: str) -> SpanResult:
        """One independent re-transcription (G12): language fixed, no conditioning on previous text, and the
        same ``options`` (thresholds) as the main pass."""

    def close(self) -> None: ...


class Action(StrEnum):
    FAIL = "FAIL"      # fenced FAILED commit with ``outcome_code``, then a normal return
    RETRY = "RETRY"    # raise TransientJobError; the queue retries with backoff
    REPIN = "REPIN"    # fenced restart on ``target_profile`` under a fresh generation (G1)


@dataclass(frozen=True)
class Decision:
    action: Action
    outcome_code: str | None = None
    target_profile: str | None = None
    reason: str = ""


def cpu_profile_of(config: AsrConfig, profile: str) -> str | None:
    """The first CPU profile on ``profile``'s fallback chain (itself included), else None."""
    current: str | None = profile
    while current is not None:
        if config.profile(current).device == "CPU":
            return current
        current = config.profile(current).fallback
    return None


def next_action(error: BaseException, *, config: AsrConfig, profile: str, attempt: int = 1) -> Decision:
    """The failure policy (plan §5.5, §7.4): permanent / transient / missing model / unsupported media /
    OOM and GPU failure. An exception that is not an AsrError is treated as ASR_FAILED, permanent."""
    device = config.profile(profile).device
    if isinstance(error, (ModelNotPinned, ModelNotPrepared, ModelInvalid, RuntimeMissing, MediaUnreadable, NoSpeech,
                          LanguageUndetected, AudioUnavailable)):
        return Decision(Action.FAIL, error.code, reason=str(error))
    if isinstance(error, Stalled):
        return Decision(Action.RETRY, ASR_STALLED, reason=str(error))
    if isinstance(error, GpuUnusable):
        cpu = cpu_profile_of(config, profile) if device == "GPU" else None
        if cpu is None:
            return Decision(Action.FAIL, ASR_FAILED, reason=str(error))
        return Decision(Action.REPIN, target_profile=cpu, reason="GPU_UNUSABLE")
    if isinstance(error, (OutOfMemory, MemoryError)):
        fallback = config.profile(profile).fallback
        if device == "GPU" and fallback is not None:
            return Decision(Action.REPIN, target_profile=fallback, reason="GPU_OOM")
        if attempt <= 1:
            return Decision(Action.RETRY, ASR_OOM, reason="out of memory")      # one transient retry on the CPU
        return Decision(Action.FAIL, ASR_OOM, reason=str(error))
    return Decision(Action.FAIL, ASR_FAILED, reason=f"{type(error).__name__}: {error}")
