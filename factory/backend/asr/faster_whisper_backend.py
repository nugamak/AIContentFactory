"""faster-whisper behind ``AsrBackend`` (S1.2c-B; DECISIONS S1.2c-B-DECODE, -ERRORS, -OFFLINE, -REJECTED).

One engine, one profile, one native process (DECISIONS S1.2c-B-ADMISSION). ``import_runtime`` imports the pinned
runtime lazily: on the GPU only after the pinned cuBLAS is preloaded (S1.2c-CUBLAS), and always with
``HF_HUB_OFFLINE=1`` set in this process first. ``load`` builds the model ONCE from the validated local directory
with ``local_files_only=True``: nothing is ever downloaded. Every call passes the decoding arguments explicitly:
the tunables from ``configs/asr.toml`` (``DecodeOptions``, part of the G8 identity) and the neutral ones from
``FIXED_TRANSCRIBE_ARGS``, which are pinned together with the library version (``BACKEND_VERSION`` in the
producer).

Times: faster-whisper reports seconds; they become integer microseconds of the SOURCE domain by one rounding rule
(``seconds_to_us``). Sample 0 of the prepared WAV is SOURCE 0, so the main pass needs no offset and a G12 span adds
the exact time of its first sample.

Failures: an exception from the engine becomes an AsrError by its type (``backend.classify_engine_error``). On the
GPU any engine exception poisons the backend: it makes no further engine call, ``close`` keeps the native objects
referenced and the process ends with ``os._exit`` (the runner), so nothing is torn down on a GPU that has just
failed (a second CTranslate2 GPU call after a failure can hang, S1.2c preflight). Exceptions raised by the caller's
own callbacks (cancellation, the language check) pass through untouched and poison nothing.

A G12 span never reports ``rejected_by_thresholds``: faster-whisper 1.2.1 has no structured signal for it and log
text is never an input (DECISIONS S1.2c-B-REJECTED), so a span without words is EMPTY.
"""

from __future__ import annotations

import gc
import importlib
import math
import os
from collections.abc import Callable, Iterator, MutableMapping
from dataclasses import dataclass
from importlib import metadata
from types import ModuleType
from typing import Any

from factory.backend.asr import gpu_runtime
from factory.backend.asr.audio import SAMPLE_RATE, PcmAudio, sample_after, sample_at, time_of_sample
from factory.backend.asr.backend import (
    AsrError,
    AudioSamples,
    BackendFailure,
    GpuUnusable,
    ModelNotPrepared,
    RuntimeMissing,
    classify_engine_error,
)
from factory.backend.asr.models import LocalModel
from factory.backend.asr.types import (
    DecodeOptions,
    DetectedLanguage,
    Interval,
    Segment,
    SpanResult,
    TranscribeResult,
    Word,
)

BACKEND_VERSION = "1"                    # change with FIXED_TRANSCRIBE_ARGS or the time conversion
FASTER_WHISPER_DIST = "faster-whisper"
FASTER_WHISPER_VERSION = "1.2.1"         # pyproject.toml, extra asr
CUDA_DEVICE_INDEX = 0                    # V1 has one GPU (the GPU lock is GPU0)
CUDA_DEVICE_NOT_VISIBLE = "CUDA_DEVICE_NOT_VISIBLE"
DEVICES = {"GPU": "cuda", "CPU": "cpu"}
OFFLINE_ENV = "HF_HUB_OFFLINE"

# faster-whisper 1.2.1's own values for every transcription argument that is neither tuned in configs/asr.toml nor
# set per call: no prompt, prefix or hotwords, neutral penalties, the default token suppression, punctuation and
# timestamp handling. They are passed explicitly so nothing depends on a library default; a test compares them with
# the pinned library's signature.
FIXED_TRANSCRIBE_ARGS: dict[str, Any] = {
    "task": "transcribe",
    "log_progress": False,
    "length_penalty": 1.0,
    "repetition_penalty": 1.0,
    "no_repeat_ngram_size": 0,
    "initial_prompt": None,
    "prefix": None,
    "suppress_blank": True,
    "suppress_tokens": [-1],
    "without_timestamps": False,
    "max_initial_timestamp": 1.0,
    "prepend_punctuations": "\"'“¿([{-",
    "append_punctuations": "\"'.。,，!！?？:：”)]}、",
    "multilingual": False,
    "max_new_tokens": None,
    "chunk_length": None,
    "clip_timestamps": "0",
    "hallucination_silence_threshold": None,
    "hotwords": None,
}

_RETAINED: list[Any] = []                # native objects of a failed GPU engine stay alive until the process exits


@dataclass(frozen=True)
class EngineSpec:
    """What one backend runs: a validated local model on one device."""

    model: LocalModel
    device: str                          # "GPU" | "CPU" (the profile's device)
    compute_type: str
    cpu_threads: int
    seed: int


@dataclass(frozen=True)
class Runtime:
    faster_whisper: Any
    vad: Any
    ctranslate2: Any
    numpy: Any
    versions: dict[str, str]


def seconds_to_us(seconds: Any) -> int:
    """Engine seconds -> integer µs (round half to even). A missing or non-finite time is an engine failure."""
    value = float(seconds)
    if not math.isfinite(value):
        raise BackendFailure("the engine returned a non-finite time")
    return int(round(value * 1_000_000))


def _score(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise BackendFailure("the engine returned a non-finite score")
    return number


def import_runtime(device: str, *, prepare_cublas: Callable[[], Any] = gpu_runtime.prepare_cublas,
                   import_module: Callable[[str], ModuleType] = importlib.import_module,
                   version_of: Callable[[str], str] = metadata.version,
                   environ: MutableMapping[str, str] = os.environ) -> Runtime:
    """The pinned runtime for ``device``. GPU: the pinned cuBLAS first (its errors -> GpuUnusable); then the pinned
    versions are checked before anything is imported (-> RuntimeMissing), offline mode is set and verified, and
    ctranslate2, numpy and faster-whisper are imported. Makes no CUDA call."""
    if device not in DEVICES:
        raise ValueError(f"unknown ASR device {device!r}")
    versions: dict[str, str] = {"backend": BACKEND_VERSION}
    if device == "GPU":
        try:
            cublas = prepare_cublas()
        except gpu_runtime.GpuRuntimeError as exc:
            raise GpuUnusable(f"{exc.code}: {exc}") from None
        versions["cublas"] = ".".join(str(part) for part in cublas.version)
    for dist, pinned in ((gpu_runtime.CTRANSLATE2_DIST, gpu_runtime.CTRANSLATE2_VERSION),
                         (FASTER_WHISPER_DIST, FASTER_WHISPER_VERSION)):
        try:
            installed = version_of(dist)
        except metadata.PackageNotFoundError:
            raise RuntimeMissing(f"{dist} is not installed (the asr extra)") from None
        if installed != pinned:
            raise RuntimeMissing(f"{dist} {installed} is not the pinned {pinned}")
        versions[dist.replace("-", "_")] = installed
    environ[OFFLINE_ENV] = "1"           # before huggingface_hub is imported (DECISIONS S1.2c-B-OFFLINE)
    try:
        ct2 = import_module("ctranslate2")
        np = import_module("numpy")
        fw = import_module("faster_whisper")
        vad = import_module("faster_whisper.vad")
        hub = import_module("huggingface_hub.constants")
    except (ImportError, OSError) as exc:
        raise RuntimeMissing(f"the ASR runtime cannot be imported ({type(exc).__name__})") from None
    if getattr(hub, OFFLINE_ENV, None) is not True:
        raise RuntimeMissing("huggingface_hub is not in offline mode (it was imported before the ASR runtime)")
    for dist in ("onnxruntime", "numpy", "tokenizers"):
        try:
            versions[dist] = version_of(dist)
        except metadata.PackageNotFoundError:
            continue
    return Runtime(fw, vad, ct2, np, versions)


class FasterWhisperBackend:
    """``AsrBackend`` over one faster-whisper model. Use ``open_backend``; call ``load`` once before decoding."""

    def __init__(self, spec: EngineSpec, runtime: Runtime) -> None:
        if spec.device not in DEVICES:
            raise ValueError(f"unknown ASR device {spec.device!r}")
        self.spec, self.runtime = spec, runtime
        self.poisoned = False
        self._model: Any = None
        self._loaded = False

    @property
    def versions(self) -> dict[str, str]:
        return dict(self.runtime.versions)

    def samples(self, audio: PcmAudio) -> AudioSamples:
        """The float32 mono array faster-whisper reads (its own int16 scaling)."""
        np = self.runtime.numpy
        return np.frombuffer(audio.data, dtype="<i2").astype(np.float32) / 32768.0

    # -- VAD (CPU, no model) -------------------------------------------------------------------------------
    def vad_options(self, options: DecodeOptions) -> Any:
        return self.runtime.vad.VadOptions(
            threshold=options.vad_threshold, neg_threshold=None,
            min_speech_duration_ms=options.vad_min_speech_duration_ms,
            max_speech_duration_s=options.max_speech_duration_s,
            min_silence_duration_ms=options.min_silence_duration_ms, speech_pad_ms=options.vad_speech_pad_ms)

    def detect_speech(self, samples: AudioSamples, options: DecodeOptions) -> list[Interval]:
        """The Silero VAD with the main pass's options (the bundled model, onnxruntime CPU). Never touches the GPU."""
        try:
            chunks = self.runtime.vad.get_speech_timestamps(samples, self.vad_options(options),
                                                            sampling_rate=SAMPLE_RATE)
        except Exception as exc:
            raise classify_engine_error(exc, device="CPU") from exc
        return [Interval(time_of_sample(int(c["start"])), time_of_sample(int(c["end"]))) for c in chunks]

    # -- model ----------------------------------------------------------------------------------------------
    def load(self) -> None:
        """Build the model once from the validated directory (local files only). On the GPU, CUDA must see a device."""
        if self.poisoned:
            raise GpuUnusable("the engine already failed in this process")
        if self._loaded:
            raise RuntimeError("the model is loaded once per backend")
        self._loaded = True
        directory = self.spec.model.directory
        if not directory.is_dir():
            raise ModelNotPrepared(f"model {self.spec.model.role!r} is not prepared; nothing is downloaded at runtime")
        ct2 = self.runtime.ctranslate2
        try:
            if self.spec.device == "GPU" and ct2.get_cuda_device_count() < 1:
                raise GpuUnusable(f"{CUDA_DEVICE_NOT_VISIBLE}: CUDA sees no device")
            ct2.set_random_seed(self.spec.seed)
            self._model = self.runtime.faster_whisper.WhisperModel(
                str(directory), device=DEVICES[self.spec.device], device_index=CUDA_DEVICE_INDEX,
                compute_type=self.spec.compute_type, cpu_threads=self.spec.cpu_threads, num_workers=1,
                local_files_only=True)
        except AsrError:
            raise
        except Exception as exc:
            raise self._engine_failed(exc) from exc

    def _ready(self) -> Any:
        if self.poisoned:
            raise GpuUnusable("the engine already failed in this process")
        if self._model is None:
            raise RuntimeError("load() must run before decoding")
        return self._model

    def _args(self, options: DecodeOptions, *, vad: bool, condition: bool) -> dict[str, Any]:
        use_vad = vad and options.vad_filter
        return {
            **FIXED_TRANSCRIBE_ARGS,
            "beam_size": options.beam_size, "best_of": options.best_of, "patience": options.patience,
            "temperature": list(options.temperatures),
            "compression_ratio_threshold": options.compression_ratio_threshold,
            "log_prob_threshold": options.log_prob_threshold, "no_speech_threshold": options.no_speech_threshold,
            "condition_on_previous_text": condition,
            "prompt_reset_on_temperature": options.prompt_reset_on_temperature,
            "word_timestamps": options.word_timestamps,
            "vad_filter": use_vad, "vad_parameters": self.vad_options(options) if use_vad else None,
            "language_detection_threshold": options.language_detection_threshold,
            "language_detection_segments": options.language_detection_segments,
        }

    # -- decoding ---------------------------------------------------------------------------------------------
    def transcribe(self, samples: AudioSamples, options: DecodeOptions, *, language: str | None,
                   on_segment: Callable[[Segment], None],
                   on_language: Callable[[DetectedLanguage], None] | None = None) -> TranscribeResult:
        model = self._ready()
        args = self._args(options, vad=True, condition=options.condition_on_previous_text)
        try:
            pieces, info = model.transcribe(samples, language=language, **args)
        except Exception as exc:
            raise self._engine_failed(exc) from exc
        detected = DetectedLanguage(str(info.language), _score(info.language_probability),
                                    "CONFIGURED" if language else "DETECTED")
        if on_language is not None:
            on_language(detected)
        segments: list[Segment] = []
        for piece in self._pieces(pieces):
            segment = self._segment(len(segments), piece, offset_us=0)
            segments.append(segment)
            on_segment(segment)
        return TranscribeResult(detected, tuple(segments))

    def transcribe_span(self, samples: AudioSamples, span: Interval, options: DecodeOptions, *,
                        language: str) -> SpanResult:
        """One independent re-transcription of ``span`` (G12): language fixed, no VAD, no conditioning on previous
        text, the main pass's thresholds."""
        model = self._ready()
        first, last = sample_at(span.start_us), min(len(samples), sample_after(span.end_us))
        if last <= first:
            return SpanResult()
        offset_us = time_of_sample(first)
        args = self._args(options, vad=False, condition=False)
        try:
            pieces, _info = model.transcribe(samples[first:last], language=language, **args)
        except Exception as exc:
            raise self._engine_failed(exc) from exc
        found = [self._segment(i, piece, offset_us=offset_us) for i, piece in enumerate(self._pieces(pieces))]
        return SpanResult(tuple(found))

    def _pieces(self, pieces: Iterator[Any]) -> Iterator[Any]:
        """The engine's lazy segment iterator; an exception raised by the engine while decoding is classified."""
        while True:
            try:
                piece = next(pieces)
            except StopIteration:
                return
            except Exception as exc:
                raise self._engine_failed(exc, pieces) from exc
            yield piece

    @staticmethod
    def _segment(index: int, piece: Any, *, offset_us: int) -> Segment:
        words = tuple(Word(offset_us + seconds_to_us(w.start), offset_us + seconds_to_us(w.end), str(w.word),
                           _score(w.probability)) for w in (piece.words or ()))
        return Segment(index, offset_us + seconds_to_us(piece.start), offset_us + seconds_to_us(piece.end),
                       str(piece.text), words, avg_logprob=_score(piece.avg_logprob),
                       no_speech_prob=_score(piece.no_speech_prob), compression_ratio=_score(piece.compression_ratio))

    # -- failure and teardown -------------------------------------------------------------------------------------
    def _engine_failed(self, error: Exception, *keep: Any) -> AsrError:
        """Classify an engine exception; on the GPU, poison the backend and keep every native object alive."""
        if self.spec.device == "GPU":
            self.poisoned = True
            _RETAINED.extend(o for o in (self._model, *keep) if o is not None)
        return classify_engine_error(error, device=self.spec.device)

    def close(self) -> None:
        """A healthy engine is released (on the GPU: before the lock is). A poisoned one is never torn down: its
        native objects were retained when it failed and live until the process exits."""
        if self.poisoned:
            return
        self._model = None
        gc.collect()


def open_backend(spec: EngineSpec, *, runtime: Runtime | None = None) -> FasterWhisperBackend:
    """The backend for ``spec``, importing the pinned runtime now (no model is loaded yet)."""
    return FasterWhisperBackend(spec, runtime if runtime is not None else import_runtime(spec.device))
