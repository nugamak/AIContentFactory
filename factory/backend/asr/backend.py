"""The ASR backend boundary, the errors it raises and what the stage does about each (S1 plan §5.5, §7.4, G1).

``AsrBackend`` is all the stage knows about an engine. The faster-whisper implementation arrives with S1.2c
and imports its runtime lazily; tests use a stub that implements the same Protocol. ``next_action`` is the
pure failure policy: it maps an error to FAIL (a fenced domain outcome), RETRY (a transient job error) or
REPIN (a fresh-generation move to the fallback profile).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from factory.backend.asr.config import AsrConfig
from factory.backend.asr.types import DecodeOptions, Interval, Segment, SpanResult, TranscribeResult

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
    """The GPU runtime cannot be used at all (no CUDA, missing DLL, failed probe)."""


class OutOfMemory(AsrError):
    code = ASR_OOM


class Stalled(AsrError):
    code = ASR_STALLED


class BackendFailure(AsrError):
    """Any other exception from model load, ``transcribe()`` or segment iteration (plan §7.4)."""


class AsrBackend(Protocol):
    """What the stage needs from an engine. Times are SOURCE microseconds; ``samples`` start at SOURCE 0."""

    def detect_speech(self, samples: AudioSamples, options: DecodeOptions) -> Sequence[Interval]:
        """Acoustic speech intervals from the bundled Silero VAD, with the same VAD options as the main pass."""

    def transcribe(self, samples: AudioSamples, options: DecodeOptions, *, language: str | None,
                   on_segment: Callable[[Segment], None]) -> TranscribeResult:
        """Main pass. ``language=None`` detects. ``on_segment`` is called per finished segment (progress, cancel)."""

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


def _cpu_profile_of(config: AsrConfig, profile: str) -> str | None:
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
    if isinstance(error, (ModelNotPinned, ModelNotPrepared, ModelInvalid, RuntimeMissing, MediaUnreadable)):
        return Decision(Action.FAIL, error.code, reason=str(error))
    if isinstance(error, Stalled):
        return Decision(Action.RETRY, ASR_STALLED, reason=str(error))
    if isinstance(error, GpuUnusable):
        cpu = _cpu_profile_of(config, profile) if device == "GPU" else None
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
