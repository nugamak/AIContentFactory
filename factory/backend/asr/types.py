"""Value types shared by the ASR modules. All times are integer microseconds in the SOURCE time domain."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime


def as_utc(value: datetime) -> datetime:
    """The one UTC rule for every wall-clock time the ASR code accepts or persists: it must be timezone-aware
    (a naive value is rejected, never read as host-local time) and it is returned converted to UTC."""
    if not isinstance(value, datetime):
        raise TypeError(f"expected a datetime, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("a timezone-aware datetime is required; naive datetimes are not accepted")
    return value.astimezone(UTC)


@dataclass(frozen=True)
class Interval:
    start_us: int
    end_us: int

    def __post_init__(self) -> None:
        if self.start_us < 0 or self.end_us < self.start_us:
            raise ValueError(f"invalid interval {self.start_us}..{self.end_us}")

    @property
    def length_us(self) -> int:
        return self.end_us - self.start_us

    def overlaps(self, other: Interval) -> bool:
        return self.start_us < other.end_us and other.start_us < self.end_us


@dataclass(frozen=True)
class Word:
    start_us: int
    end_us: int
    text: str
    probability: float | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Segment:
    id: int
    start_us: int
    end_us: int
    text: str
    words: tuple[Word, ...] = ()
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    compression_ratio: float | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class SpanResult:
    """What a backend returns for one re-transcribed span (G12)."""

    segments: tuple[Segment, ...] = ()
    rejected_by_thresholds: bool = False   # the normal anti-hallucination thresholds dropped the text


@dataclass(frozen=True)
class DetectedLanguage:
    code: str
    probability: float
    source: str                            # DETECTED | CONFIGURED


@dataclass(frozen=True)
class DecodeOptions:
    """The output-affecting decode options the backend must apply. The same object serves the main pass and
    every G12 span, so recovery can never use looser thresholds than the main pass; a span only fixes the
    language, skips the VAD and drops the conditioning on previous text (plan G12 point 4)."""

    beam_size: int
    word_timestamps: bool
    vad_filter: bool
    min_silence_duration_ms: int
    max_speech_duration_s: float
    no_speech_threshold: float
    log_prob_threshold: float
    compression_ratio_threshold: float
    best_of: int
    patience: float
    temperatures: tuple[float, ...]
    condition_on_previous_text: bool
    prompt_reset_on_temperature: float
    vad_threshold: float
    vad_min_speech_duration_ms: int
    vad_speech_pad_ms: int
    language_detection_threshold: float
    language_detection_segments: int


@dataclass(frozen=True)
class TranscribeResult:
    language: DetectedLanguage
    segments: tuple[Segment, ...]


@dataclass
class CoverageWarning:
    code: str
    start_us: int
    end_us: int


@dataclass
class RecoveryAttempt:
    start_us: int
    end_us: int
    padding_us: int
    reason: str
    words_recovered: int = 0
    duration_ms: int = 0
    outcome: str = "EMPTY"                 # RECOVERED | EMPTY | REJECTED_BY_THRESHOLDS


@dataclass
class SanitiseReport:
    words_in: int = 0
    words_out: int = 0
    dropped_empty: int = 0
    order_fixed: int = 0
    overlap_trimmed: int = 0
    extended: int = 0
    short_unfixable: int = 0
    segments_expanded: int = 0
