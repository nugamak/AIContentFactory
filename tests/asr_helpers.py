"""Test-only builders and a stub ASR backend for the S1.2a unit tests. Not part of the package: production
has no fake backend (DECISIONS S1-DEFERRED-ACTIVATION: no fake or no-op handlers)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from factory.backend.asr.config import AsrConfig, load_asr_config
from factory.backend.asr.types import (
    DecodeOptions,
    DetectedLanguage,
    Interval,
    Segment,
    SpanResult,
    TranscribeResult,
    Word,
)

ROOT = Path(__file__).resolve().parent.parent
S = 1_000_000


def config() -> AsrConfig:
    return load_asr_config(ROOT / "configs" / "asr.toml")


def word(start_s: float, end_s: float, text: str = "w", prob: float | None = 0.9, flags: tuple[str, ...] = ()) -> Word:
    return Word(int(start_s * S), int(end_s * S), text, prob, flags)


def segment(seg_id: int, words: Sequence[Word], *, start_s: float | None = None, end_s: float | None = None,
            text: str | None = None, **extra) -> Segment:
    start = int(start_s * S) if start_s is not None else min(w.start_us for w in words)
    end = int(end_s * S) if end_s is not None else max(w.end_us for w in words)
    return Segment(seg_id, start, end, text if text is not None else " ".join(w.text for w in words),
                   tuple(words), **extra)


def interval(start_s: float, end_s: float) -> Interval:
    return Interval(int(start_s * S), int(end_s * S))


def words_run(start_s: float, count: int, step_s: float = 0.4, length_s: float = 0.3, prefix: str = "w") -> list[Word]:
    return [word(start_s + i * step_s, start_s + i * step_s + length_s, f"{prefix}{i}") for i in range(count)]


class StubBackend:
    """Implements ``AsrBackend`` from canned answers; records what it was asked."""

    def __init__(self, *, speech: Sequence[Interval] = (), segments: Sequence[Segment] = (),
                 language: DetectedLanguage | None = None,
                 span: Callable[[Interval], SpanResult] | None = None) -> None:
        self.speech, self.segments = list(speech), tuple(segments)
        self.language = language or DetectedLanguage("ru", 0.98, "DETECTED")
        self.span = span or (lambda _i: SpanResult())
        self.span_calls: list[tuple[Interval, DecodeOptions, str]] = []
        self.main_calls: list[tuple[DecodeOptions, str | None]] = []
        self.closed = False

    def detect_speech(self, samples, options) -> list[Interval]:
        return list(self.speech)

    def transcribe(self, samples, options, *, language, on_segment, on_language=None) -> TranscribeResult:
        self.main_calls.append((options, language))
        if on_language is not None:
            on_language(self.language)
        for seg in self.segments:
            on_segment(seg)
        return TranscribeResult(self.language, self.segments)

    def transcribe_span(self, samples, span, options, *, language) -> SpanResult:
        self.span_calls.append((span, options, language))
        return self.span(span)

    def close(self) -> None:
        self.closed = True


class FakeClock:
    """A clock that advances only when told to (never sleeps)."""

    def __init__(self, step_s: float = 0.0) -> None:
        self.now, self.step = 0.0, step_s

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value
